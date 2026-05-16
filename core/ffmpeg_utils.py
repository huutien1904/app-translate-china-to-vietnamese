"""
core/ffmpeg_utils.py — All FFmpeg / FFprobe operations.

Fixes vs original:
  - build_dub_track: progressive mixing (tránh filter_complex quá dài)
  - render_final: handle video có/không có audio stream
  - burn_subtitles: tích hợp đốt phụ đề tiếng Việt vào video
  - Tất cả path dùng as_posix() tránh lỗi backslash Windows
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from core.transcriber import Subtitle


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _run(cmd: List[str], cwd: Optional[str] = None) -> subprocess.CompletedProcess:
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=flags,
        cwd=cwd,
        check=False,
    )


def _posix(path: Path) -> str:
    """Convert path to forward-slash string safe for FFmpeg arguments."""
    return path.as_posix()


# ---------------------------------------------------------------------------
# FFmpegProcessor
# ---------------------------------------------------------------------------

class FFmpegProcessor:

    # ------------------------------------------------------------------
    # Probe helpers
    # ------------------------------------------------------------------

    def get_duration(self, path: Path) -> float:
        cmd = [
            "ffprobe", "-v", "quiet",
            "-print_format", "json",
            "-show_format", "-show_streams",
            _posix(path),
        ]
        r = _run(cmd)
        if r.returncode != 0:
            return 0.0
        try:
            data = json.loads(r.stdout)
            dur = data.get("format", {}).get("duration")
            if dur:
                return float(dur)
            for s in data.get("streams", []):
                d = s.get("duration")
                if d:
                    return float(d)
        except (json.JSONDecodeError, ValueError):
            pass
        return 0.0

    def has_audio_stream(self, path: Path) -> bool:
        cmd = [
            "ffprobe", "-v", "quiet",
            "-print_format", "json",
            "-show_streams", "-select_streams", "a",
            _posix(path),
        ]
        r = _run(cmd)
        if r.returncode != 0:
            return False
        try:
            data = json.loads(r.stdout)
            return len(data.get("streams", [])) > 0
        except (json.JSONDecodeError, ValueError):
            return False

    # ------------------------------------------------------------------
    # Audio speed adjustment
    # ------------------------------------------------------------------

    def adjust_speed(self, src: Path, dst: Path, ratio: float) -> Path:
        ratio = max(0.25, min(4.0, ratio))
        if abs(ratio - 1.0) < 0.04:
            shutil.copy2(src, dst)
            return dst

        filters: List[str] = []
        r = ratio
        while r > 2.0:
            filters.append("atempo=2.0")
            r /= 2.0
        while r < 0.5:
            filters.append("atempo=0.5")
            r *= 2.0
        filters.append(f"atempo={r:.6f}")

        cmd = [
            "ffmpeg", "-y",
            "-i", _posix(src),
            "-filter:a", ",".join(filters),
            _posix(dst),
        ]
        result = _run(cmd)
        if result.returncode != 0:
            raise RuntimeError(f"Điều chỉnh tốc độ thất bại:\n{result.stderr[-300:]}")
        return dst

    # ------------------------------------------------------------------
    # Silence generator
    # ------------------------------------------------------------------

    def make_silence(self, duration: float, out: Path) -> Path:
        cmd = [
            "ffmpeg", "-y",
            "-f", "lavfi",
            "-i", "anullsrc=r=44100:cl=mono",
            "-t", f"{duration:.3f}",
            "-c:a", "pcm_s16le",
            _posix(out),
        ]
        r = _run(cmd)
        if r.returncode != 0:
            raise RuntimeError(f"Tạo silence thất bại:\n{r.stderr[-200:]}")
        return out

    # ------------------------------------------------------------------
    # Build dub track — progressive mixing (tránh filter_complex quá dài)
    # ------------------------------------------------------------------

    def build_dub_track(
        self,
        subtitles: List[Subtitle],
        tts_files: List[Optional[Path]],
        video_duration: float,
        work_dir: Path,
        progress_callback: Optional[Callable[[str], None]] = None,
    ) -> Path:

        # Step A: speed-adjust mỗi clip
        if progress_callback:
            progress_callback("🎛️ Đang điều chỉnh tốc độ giọng nói...")

        adjusted: List[Tuple[Subtitle, Path]] = []
        for sub, tts_file in zip(subtitles, tts_files):
            if tts_file is None or not tts_file.exists():
                continue
            tts_dur = self.get_duration(tts_file)
            seg_dur = sub.duration
            if tts_dur <= 0:
                continue
            if seg_dur > 0 and tts_dur > seg_dur * 1.05:
                ratio = tts_dur / seg_dur
                adj = work_dir / f"adj_{sub.index:04d}.wav"
                try:
                    self.adjust_speed(tts_file, adj, ratio)
                    adjusted.append((sub, adj))
                except Exception as exc:
                    print(f"[FFmpeg] speed adjust sub {sub.index}: {exc}")
                    adjusted.append((sub, tts_file))
            else:
                adjusted.append((sub, tts_file))

        if progress_callback:
            progress_callback("🔀 Đang ghép luồng âm thanh lồng tiếng...")

        # Step B: tạo silence base
        base = work_dir / "silence_base.wav"
        self.make_silence(video_duration + 1, base)

        if not adjusted:
            return base

        # Step C: progressive mixing — mix từng clip vào base
        # Tránh filter_complex quá dài trên Windows
        current = base
        total = len(adjusted)
        for idx, (sub, clip) in enumerate(adjusted):
            if progress_callback and idx % 5 == 0:
                progress_callback(f"🔀 Đang ghép audio... ({idx+1}/{total})")

            delay_ms = int(sub.start * 1000)
            nxt = work_dir / f"mix_{idx:04d}.wav"

            fc = (
                f"[1:a]adelay={delay_ms}|{delay_ms}[delayed];"
                f"[0:a][delayed]amix=inputs=2:duration=first:"
                f"dropout_transition=0:normalize=0[out]"
            )
            cmd = [
                "ffmpeg", "-y",
                "-i", _posix(current),
                "-i", _posix(clip),
                "-filter_complex", fc,
                "-map", "[out]",
                "-c:a", "pcm_s16le",
                "-ar", "44100",
                _posix(nxt),
            ]
            r = _run(cmd)
            if r.returncode != 0:
                print(f"[FFmpeg] Mix sub {sub.index} lỗi, bỏ qua: {r.stderr[-200:]}")
                continue  # bỏ qua segment lỗi, không dừng toàn bộ
            current = nxt

        # Cắt đúng độ dài video
        dub_track = work_dir / "dub_track.wav"
        cmd = [
            "ffmpeg", "-y",
            "-i", _posix(current),
            "-t", f"{video_duration:.3f}",
            "-c:a", "pcm_s16le",
            _posix(dub_track),
        ]
        r = _run(cmd)
        if r.returncode != 0:
            raise RuntimeError(f"Cắt dub track thất bại:\n{r.stderr[-300:]}")

        return dub_track

    # ------------------------------------------------------------------
    # Save SRT with safe path (no spaces, forward slash) for FFmpeg filter
    # ------------------------------------------------------------------

    @staticmethod
    def save_srt_safe(subtitles: List[Subtitle], work_dir: Path) -> Path:
        """Lưu SRT vào work_dir/subs.srt với bản dịch tiếng Việt."""
        srt_path = work_dir / "subs.srt"
        with open(srt_path, "w", encoding="utf-8") as fh:
            for sub in subtitles:
                text = (sub.translated or sub.text).strip()
                fh.write(f"{sub.index}\n"
                         f"{sub.start_srt} --> {sub.end_srt}\n"
                         f"{text}\n\n")
        return srt_path

    # ------------------------------------------------------------------
    # Final render  (với tuỳ chọn burn subtitle)
    # ------------------------------------------------------------------

    def render_final(
        self,
        video_path: Path,
        dub_track: Path,
        output_path: Path,
        original_volume: float = 0.10,
        dub_volume: float = 1.50,
        subtitle_path: Optional[Path] = None,   # None = không đốt phụ đề
        progress_callback: Optional[Callable[[str], None]] = None,
    ) -> Path:

        if progress_callback:
            progress_callback("🎬 Đang render video hoàn chỉnh...")

        has_audio = self.has_audio_stream(video_path)

        # --- Audio filter ---
        if has_audio:
            audio_fc = (
                f"[0:a]volume={original_volume:.4f}[orig];"
                f"[1:a]volume={dub_volume:.4f}[dub];"
                f"[orig][dub]amix=inputs=2:duration=first:"
                f"dropout_transition=2:normalize=0[audio]"
            )
        else:
            # Video không có audio stream → chỉ dùng dub track
            audio_fc = f"[1:a]volume={dub_volume:.4f}[audio]"

        # --- Video filter (subtitle burn) ---
        if subtitle_path and subtitle_path.exists():
            # Dùng relative path + cwd=work_dir để tránh lỗi Windows path
            srt_name = subtitle_path.name
            style = (
                "FontSize=20,FontName=Arial,"
                "PrimaryColour=&H00FFFFFF,"   # chữ trắng
                "OutlineColour=&H00000000,"   # viền đen
                "BorderStyle=1,Outline=2,"
                "Alignment=2"                  # căn giữa dưới
            )
            video_filter = f"subtitles={srt_name}:force_style='{style}'"
            cwd = str(subtitle_path.parent)
        else:
            video_filter = None
            cwd = None

        # --- Build command ---
        cmd = [
            "ffmpeg", "-y",
            "-i", _posix(video_path),
            "-i", _posix(dub_track),
        ]

        if video_filter:
            cmd += [
                "-filter_complex", audio_fc,
                "-map", "0:v",
                "-map", "[audio]",
                "-vf", video_filter,
                "-c:v", "libx264",   # phải re-encode để burn subtitle
                "-preset", "fast",
                "-crf", "23",
                "-c:a", "aac",
                "-b:a", "192k",
            ]
        else:
            cmd += [
                "-filter_complex", audio_fc,
                "-map", "0:v",
                "-map", "[audio]",
                "-c:v", "copy",     # không burn → copy stream giữ chất lượng
                "-c:a", "aac",
                "-b:a", "192k",
            ]

        cmd.append(_posix(output_path))

        if progress_callback:
            mode = "kèm phụ đề" if video_filter else "không phụ đề"
            progress_callback(f"🎬 Đang render ({mode})...")

        result = _run(cmd, cwd=cwd)
        if result.returncode != 0:
            # Fallback: nếu copy stream lỗi → thử re-encode
            if "-c:v copy" not in " ".join(cmd):
                raise RuntimeError(f"Render thất bại:\n{result.stderr[-600:]}")

            if progress_callback:
                progress_callback("⚙️ Stream copy lỗi, thử re-encode...")
            cmd2 = [c if c != "copy" else "libx264" for c in cmd]
            idx_copy = cmd2.index("libx264") if "libx264" in cmd2 else -1
            if idx_copy > 0 and cmd2[idx_copy - 1] == "-c:v":
                cmd2 = cmd2[:idx_copy] + ["libx264", "-preset", "fast", "-crf", "23"] + cmd2[idx_copy + 1:]
            result2 = _run(cmd2, cwd=cwd)
            if result2.returncode != 0:
                raise RuntimeError(f"Render thất bại:\n{result2.stderr[-600:]}")

        return output_path

    # ------------------------------------------------------------------
    # Preview với ffplay
    # ------------------------------------------------------------------

    @staticmethod
    def open_preview(video_path: Path) -> None:
        """Mở video trong ffplay (bundled với FFmpeg). Non-blocking."""
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        try:
            subprocess.Popen(
                ["ffplay", "-autoexit", "-window_title", "Preview — AI Dubbing",
                 _posix(video_path)],
                creationflags=flags,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except FileNotFoundError:
            # ffplay không có → dùng mặc định hệ thống
            if sys.platform == "win32":
                os.startfile(str(video_path))
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(video_path)])
            else:
                subprocess.Popen(["xdg-open", str(video_path)])
