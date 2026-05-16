"""
core/tts_engine.py — Multi-provider Text-to-Speech engine.

Providers
---------
  EdgeTTSEngine  — Microsoft Neural voices via edge-tts (miễn phí, cần internet)
  FPTTTSEngine   — FPT.AI Neural voices (cần API key từ fpt.ai)

Public helpers
--------------
  AVAILABLE_VOICES  : dict  label → (provider, voice_id)
  create_engine()   : factory để tạo đúng engine theo voice đã chọn
"""
import asyncio
import time
import urllib.request
import urllib.error
import json as _json
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from core.transcriber import Subtitle


# ---------------------------------------------------------------------------
# Voice registry  —  label (hiển thị trong UI) → (provider, voice_id)
# ---------------------------------------------------------------------------

AVAILABLE_VOICES: Dict[str, Tuple[str, str]] = {
    # ── Microsoft Edge TTS (miễn phí) ──────────────────────────────────────
    "[Edge] HoaiAn – Nữ Miền Nam":    ("edge", "vi-VN-HoaiAnNeural"),
    "[Edge] NamMinh – Nam Miền Bắc":  ("edge", "vi-VN-NamMinhNeural"),
    # ── FPT.AI Neural TTS (cần API key) ────────────────────────────────────
    "[FPT]  lannhi  – Nữ Miền Nam":   ("fpt",  "lannhi"),
    "[FPT]  banmai  – Nữ Miền Bắc":   ("fpt",  "banmai"),
    "[FPT]  linhsan – Nữ Miền Bắc":   ("fpt",  "linhsan"),
    "[FPT]  minhquang – Nam Miền Nam": ("fpt",  "minhquang"),
    "[FPT]  giahuy  – Nam Miền Bắc":  ("fpt",  "giahuy"),
    "[FPT]  myan    – Nữ trẻ Miền Nam":("fpt", "myan"),
}

# Labels chỉ Edge (dùng khi chưa có FPT key)
EDGE_VOICE_LABELS = [k for k, (p, _) in AVAILABLE_VOICES.items() if p == "edge"]
FPT_VOICE_LABELS  = [k for k, (p, _) in AVAILABLE_VOICES.items() if p == "fpt"]
ALL_VOICE_LABELS  = list(AVAILABLE_VOICES.keys())


# ---------------------------------------------------------------------------
# Abstract base
# ---------------------------------------------------------------------------

class BaseTTSEngine(ABC):
    """Common interface for every TTS provider."""

    @abstractmethod
    def synthesize(self, text: str, output_path: Path) -> Path:
        """Synthesise *text* to an audio file at *output_path*. Blocking."""

    def generate_all(
        self,
        subtitles: List[Subtitle],
        work_dir: Path,
        progress_callback: Optional[Callable[[str], None]] = None,
    ) -> List[Optional[Path]]:
        """Generate one audio clip per subtitle. Returns parallel list (None on failure)."""
        total = len(subtitles)
        results: List[Optional[Path]] = []

        for i, sub in enumerate(subtitles, 1):
            if progress_callback:
                provider = self.__class__.__name__.replace("Engine", "")
                progress_callback(f"🔊 [{provider}] Đang tổng hợp giọng... ({i}/{total})")

            text = (sub.translated or sub.text).strip()
            if not text:
                results.append(None)
                continue

            out = work_dir / f"tts_{sub.index:04d}.mp3"
            try:
                self.synthesize(text, out)
                results.append(out if out.exists() else None)
            except Exception as exc:
                print(f"[TTS] Sub {sub.index}: {exc}")
                results.append(None)

        return results


# ---------------------------------------------------------------------------
# Microsoft Edge TTS engine
# ---------------------------------------------------------------------------

class EdgeTTSEngine(BaseTTSEngine):
    """Uses edge-tts (Microsoft Neural, miễn phí, cần internet)."""

    _MAX_RETRY = 3

    def __init__(self, voice: str = "vi-VN-HoaiAnNeural") -> None:
        self.voice = voice

    async def _synth_async(self, text: str, path: str) -> None:
        try:
            import edge_tts
        except ImportError:
            raise RuntimeError("Chưa cài edge-tts.\nChạy: pip install edge-tts")

        last_err = None
        for attempt in range(self._MAX_RETRY):
            try:
                communicate = edge_tts.Communicate(text, self.voice)
                await communicate.save(path)
                # Verify file exists and non-empty
                if Path(path).exists() and Path(path).stat().st_size > 100:
                    return
                last_err = RuntimeError("File audio rỗng sau khi tổng hợp")
            except Exception as e:
                last_err = e
            # Wait trước khi retry
            if attempt < self._MAX_RETRY - 1:
                await asyncio.sleep(1.5 * (attempt + 1))

        raise last_err or RuntimeError("TTS thất bại sau 3 lần thử")

    def synthesize(self, text: str, output_path: Path) -> Path:
        loop = asyncio.new_event_loop()
        try:
            loop.run_until_complete(self._synth_async(text, str(output_path)))
        finally:
            loop.close()
        return output_path


# ---------------------------------------------------------------------------
# FPT.AI TTS engine
# ---------------------------------------------------------------------------

_FPT_ENDPOINT = "https://api.fpt.ai/hmi/tts/v5"
_FPT_TIMEOUT  = 30      # seconds for API call
_FPT_DL_TIMEOUT = 60    # seconds for downloading result MP3
_FPT_RETRY   = 3        # retries on transient network errors


class FPTTTSEngine(BaseTTSEngine):
    """
    FPT.AI Neural TTS  (https://fpt.ai/tts).

    Flow:
      1. POST text → API returns JSON with {"async": "<mp3_url>"}
      2. Download the mp3_url → save to output_path
    """

    def __init__(self, voice: str = "lannhi", api_key: str = "") -> None:
        self.voice = voice
        self.api_key = api_key

    # ------------------------------------------------------------------
    # Synthesize
    # ------------------------------------------------------------------

    def synthesize(self, text: str, output_path: Path) -> Path:
        if not self.api_key:
            raise RuntimeError(
                "Chưa có FPT.AI API Key.\n"
                "Vào ⚙️ Cấu hình API → nhập FPT.AI API Key."
            )

        mp3_url = self._call_api(text)
        self._download(mp3_url, output_path)
        return output_path

    # ------------------------------------------------------------------
    # Internal: POST to FPT endpoint
    # ------------------------------------------------------------------

    def _call_api(self, text: str) -> str:
        body = text.encode("utf-8")
        headers = {
            "api-key":      self.api_key,
            "voice":        self.voice,
            "speed":        "",           # default speed
            "Content-Type": "text/plain; charset=utf-8",
        }

        last_exc: Exception = RuntimeError("Unknown error")
        for attempt in range(1, _FPT_RETRY + 1):
            try:
                req = urllib.request.Request(
                    _FPT_ENDPOINT, data=body, headers=headers, method="POST"
                )
                with urllib.request.urlopen(req, timeout=_FPT_TIMEOUT) as resp:
                    raw = resp.read().decode("utf-8")

                data = _json.loads(raw)

                # FPT returns error=0 on success
                if data.get("error", -1) != 0:
                    msg = data.get("message", raw)
                    raise RuntimeError(f"FPT.AI API lỗi: {msg}")

                url = data.get("async", "")
                if not url:
                    raise RuntimeError(f"FPT.AI không trả về URL audio. Response: {raw}")
                return url

            except urllib.error.HTTPError as exc:
                body_bytes = exc.read()
                try:
                    err_json = _json.loads(body_bytes)
                    err_msg = err_json.get("message", body_bytes.decode("utf-8", "replace"))
                except Exception:
                    err_msg = body_bytes.decode("utf-8", "replace")

                if exc.code == 401:
                    raise RuntimeError(
                        "FPT.AI API Key không hợp lệ hoặc đã hết hạn.\n"
                        "Kiểm tra lại key tại console.fpt.ai"
                    )
                last_exc = RuntimeError(f"FPT.AI HTTP {exc.code}: {err_msg}")

            except urllib.error.URLError as exc:
                last_exc = RuntimeError(f"Không kết nối được FPT.AI: {exc.reason}")

            if attempt < _FPT_RETRY:
                time.sleep(1.5 * attempt)

        raise last_exc

    # ------------------------------------------------------------------
    # Internal: download result MP3
    # ------------------------------------------------------------------

    def _download(self, url: str, dest: Path) -> None:
        try:
            urllib.request.urlretrieve(url, str(dest))
        except Exception as exc:
            raise RuntimeError(f"Không tải được audio từ FPT.AI: {exc}")


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------

def create_engine(voice_label: str, fpt_api_key: str = "") -> BaseTTSEngine:
    """
    Return the correct engine instance for *voice_label*.

    Parameters
    ----------
    voice_label  : key from AVAILABLE_VOICES
    fpt_api_key  : only needed when provider == "fpt"
    """
    entry = AVAILABLE_VOICES.get(voice_label)
    if entry is None:
        # Fallback: default Edge voice
        return EdgeTTSEngine()

    provider, voice_id = entry
    if provider == "edge":
        return EdgeTTSEngine(voice=voice_id)
    if provider == "fpt":
        return FPTTTSEngine(voice=voice_id, api_key=fpt_api_key)

    raise ValueError(f"Provider không hợp lệ: {provider}")
