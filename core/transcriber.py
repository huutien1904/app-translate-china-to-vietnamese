"""
core/transcriber.py — Audio extraction (FFmpeg) and speech-to-text (faster-whisper).
"""
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, List, Optional


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

@dataclass
class Subtitle:
    """One timed speech segment."""

    index: int
    start: float       # seconds
    end: float         # seconds
    text: str
    translated: str = field(default="")

    # --- Computed properties ------------------------------------------------

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)

    @property
    def time_display(self) -> str:
        """Short human-readable time range, e.g. '01:23 → 01:27'."""
        return f"{self._fmt(self.start)} → {self._fmt(self.end)}"

    @property
    def start_srt(self) -> str:
        return self._to_srt_ts(self.start)

    @property
    def end_srt(self) -> str:
        return self._to_srt_ts(self.end)

    # --- Helpers ------------------------------------------------------------

    @staticmethod
    def _fmt(seconds: float) -> str:
        m = int(seconds // 60)
        s = int(seconds % 60)
        return f"{m:02d}:{s:02d}"

    @staticmethod
    def _to_srt_ts(seconds: float) -> str:
        h = int(seconds // 3600)
        m = int((seconds % 3600) // 60)
        s = int(seconds % 60)
        ms = int((seconds % 1) * 1000)
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


# ---------------------------------------------------------------------------
# Transcriber
# ---------------------------------------------------------------------------

class AudioTranscriber:
    """Handles audio extraction and whisper transcription."""

    def __init__(self, model_size: str = "small") -> None:
        self.model_size = model_size
        self._model = None   # lazy-loaded

    # ------------------------------------------------------------------
    # Step A: audio extraction
    # ------------------------------------------------------------------

    def extract_audio(
        self,
        video_path: Path,
        output_path: Path,
        progress_callback: Optional[Callable[[str], None]] = None,
    ) -> Path:
        """Extract mono 16 kHz WAV from *video_path* for whisper."""
        if progress_callback:
            progress_callback("🎵 Đang tách audio từ video...")

        creation_flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0

        cmd = [
            "ffmpeg", "-y",
            "-i", str(video_path),
            "-vn",
            "-acodec", "pcm_s16le",
            "-ar", "16000",
            "-ac", "1",
            str(output_path),
        ]
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            creationflags=creation_flags,
        )
        if result.returncode != 0:
            raise RuntimeError(f"FFmpeg tách audio thất bại:\n{result.stderr[-600:]}")
        return output_path

    # ------------------------------------------------------------------
    # Step B: transcription
    # ------------------------------------------------------------------

    # Kích thước xấp xỉ để hiển thị thông báo phù hợp
    _MODEL_SIZE_MB = {
        "tiny": 75, "base": 145, "small": 488,
        "medium": 1530, "large-v2": 3090,
    }

    def _load_model(self, progress_callback: Optional[Callable[[str], None]] = None):
        if self._model is None:
            try:
                from faster_whisper import WhisperModel
            except ImportError:
                raise RuntimeError(
                    "Chưa cài faster-whisper.\n"
                    "Chạy: pip install faster-whisper"
                )
            mb = self._MODEL_SIZE_MB.get(self.model_size, 0)
            if progress_callback:
                if mb >= 1000:
                    progress_callback(
                        f"⏳ Đang tải model '{self.model_size}' (~{mb} MB) lần đầu"
                        f" — có thể mất 5-15 phút, vui lòng chờ..."
                    )
                else:
                    progress_callback(
                        f"⏳ Đang tải model Whisper '{self.model_size}' (~{mb} MB)..."
                    )
            self._model = WhisperModel(
                self.model_size,
                device="cpu",
                compute_type="int8",
            )

    def transcribe(
        self,
        audio_path: Path,
        language: Optional[str] = "zh",   # mặc định cố định tiếng Trung
        progress_callback: Optional[Callable[[str], None]] = None,
    ) -> List[Subtitle]:
        """Return list of Subtitle objects detected from *audio_path*."""
        self._load_model(progress_callback)

        if progress_callback:
            progress_callback("🔍 Đang quét giọng Trung Quốc (có thể mất vài phút)...")

        segments, _info = self._model.transcribe(
            str(audio_path),
            language="zh",          # ép cứng tiếng Trung, bỏ qua auto-detect
            beam_size=5,
            best_of=5,              # tăng độ chính xác âm tiết Trung
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 500},
            without_timestamps=False,
            word_timestamps=False,
        )

        subtitles: List[Subtitle] = []
        for i, seg in enumerate(segments, 1):
            text = seg.text.strip()
            if text:
                subtitles.append(Subtitle(index=i, start=seg.start, end=seg.end, text=text))

        return subtitles

    # ------------------------------------------------------------------
    # Utility: save SRT
    # ------------------------------------------------------------------

    @staticmethod
    def save_srt(subtitles: List[Subtitle], path: Path, use_translated: bool = False) -> None:
        with open(path, "w", encoding="utf-8") as fh:
            for sub in subtitles:
                body = sub.translated if (use_translated and sub.translated) else sub.text
                fh.write(f"{sub.index}\n{sub.start_srt} --> {sub.end_srt}\n{body}\n\n")
