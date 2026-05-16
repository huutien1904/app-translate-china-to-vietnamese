"""
core/downloader.py — Downloads video from URL using yt-dlp.

Handles:
  - Extracting clean URL from messy share-text (Douyin copy-paste format)
  - Platform-specific yt-dlp options (User-Agent, headers, cookies-from-browser)
  - Fallback file detection when yt-dlp --print is unreliable
"""
import re
import subprocess
import sys
from pathlib import Path
from typing import Callable, List, Optional


# ---------------------------------------------------------------------------
# Platform profiles
# ---------------------------------------------------------------------------

# Regex to pull the first http(s) URL out of any string
_URL_RE = re.compile(r"https?://[^\s　-鿿＀-￯！。，、？「」【】…]+")

# Short-link domains that need to be followed before yt-dlp sees the content
_SHORT_DOMAINS = ("v.douyin.com", "vm.tiktok.com", "vt.tiktok.com",
                  "youtu.be", "short.cm")

PLATFORMS = {
    "🔍 Tự động nhận diện": "auto",
    "📺 YouTube":           "youtube",
    "🎵 TikTok (Quốc tế)":  "tiktok",
    "🇨🇳 Douyin (抖音)":    "douyin",
    "🌐 Khác":              "generic",
}

# yt-dlp extra args per platform
_PLATFORM_ARGS: dict[str, List[str]] = {
    "youtube": [],
    "tiktok": [
        "--add-header", "User-Agent:Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 "
                        "like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
                        "Version/17.0 Mobile/15E148 Safari/604.1",
    ],
    "douyin": [
        "--add-header", "User-Agent:Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 "
                        "like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
                        "Version/17.0 Mobile/15E148 Safari/604.1",
        "--add-header", "Referer:https://www.douyin.com/",
        "--add-header", "Accept-Language:zh-CN,zh;q=0.9",
    ],
    "generic": [],
    "auto":    [],
}


# ---------------------------------------------------------------------------
# Downloader
# ---------------------------------------------------------------------------

class VideoDownloader:
    """Wraps yt-dlp to download a single video into output_dir."""

    def __init__(self, output_dir: Path) -> None:
        self.output_dir = output_dir

    # ------------------------------------------------------------------
    # URL helpers
    # ------------------------------------------------------------------

    @staticmethod
    def extract_url(text: str) -> Optional[str]:
        """
        Pull the first HTTP(S) URL out of arbitrary text.

        Douyin share-text example:
          '1.53 Eus:/ :7pm 学会这招  https://v.douyin.com/x5Gqfd_qeh4/
           复制此链接，打开Dou音搜索，直接观看视频！'
        Returns:
          'https://v.douyin.com/x5Gqfd_qeh4/'
        """
        text = text.strip()
        # Already a clean URL
        if re.match(r"^https?://\S+$", text):
            return text
        m = _URL_RE.search(text)
        return m.group(0).rstrip("/.,;") + ("/" if m and m.group(0).endswith("/") else "") if m else None

    @staticmethod
    def detect_platform(url: str) -> str:
        """Guess platform from URL for applying correct headers."""
        url_l = url.lower()
        if "douyin.com" in url_l or "iesdouyin.com" in url_l:
            return "douyin"
        if "tiktok.com" in url_l:
            return "tiktok"
        if "youtube.com" in url_l or "youtu.be" in url_l:
            return "youtube"
        return "generic"

    @staticmethod
    def is_url(text: str) -> bool:
        return _URL_RE.search(text) is not None

    # ------------------------------------------------------------------
    # Download
    # ------------------------------------------------------------------

    def download(
        self,
        url_or_text: str,
        platform: str = "auto",
        progress_callback: Optional[Callable[[str], None]] = None,
    ) -> Path:
        """
        Download video and return local path.

        Parameters
        ----------
        url_or_text : raw URL or share-text containing a URL
        platform    : key from PLATFORMS values, e.g. "douyin" / "auto"
        """
        # 1. Extract clean URL from share-text if needed
        clean_url = self.extract_url(url_or_text)
        if not clean_url:
            raise RuntimeError(
                "Không tìm thấy URL hợp lệ trong văn bản đã dán.\n"
                "Hãy kiểm tra lại link hoặc dán đúng URL."
            )

        # 2. Auto-detect platform when not specified
        if platform == "auto":
            platform = self.detect_platform(clean_url)

        if progress_callback:
            platform_label = next(
                (k for k, v in PLATFORMS.items() if v == platform), platform
            )
            progress_callback(f"🔄 [{platform_label}] Đang tải video…  {clean_url}")

        # 3. Build yt-dlp command
        output_template = str(self.output_dir / "%(title).80s.%(ext)s")
        extra = _PLATFORM_ARGS.get(platform, [])

        cmd = [
            "yt-dlp",
            "--format", "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best",
            "--merge-output-format", "mp4",
            "--output", output_template,
            "--no-playlist",
            "--print", "after_move:filepath",
            "--no-warnings",
            *extra,
            clean_url,
        ]

        creation_flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=creation_flags,
            )
        except FileNotFoundError:
            raise RuntimeError("Không tìm thấy yt-dlp.\nChạy: pip install yt-dlp")

        if result.returncode != 0:
            stderr = result.stderr.strip()
            # Douyin geo-block hint
            if "douyin" in clean_url and ("403" in stderr or "not available" in stderr.lower()):
                raise RuntimeError(
                    "Douyin từ chối tải (có thể bị chặn IP hoặc video private).\n\n"
                    f"Chi tiết lỗi:\n{stderr[-400:]}"
                )
            raise RuntimeError(f"yt-dlp lỗi:\n{stderr[-600:]}")

        # 4. Find output file
        for line in reversed(result.stdout.strip().splitlines()):
            candidate = Path(line.strip())
            if candidate.exists() and candidate.is_file():
                return candidate

        # Fallback: newest mp4
        mp4_files = sorted(
            self.output_dir.glob("*.mp4"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        if mp4_files:
            return mp4_files[0]

        raise RuntimeError(
            "yt-dlp chạy xong nhưng không tìm thấy file video.\n"
            f"stdout: {result.stdout[-300:]}"
        )
