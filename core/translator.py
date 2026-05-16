"""
core/translator.py — Batch subtitle translation via OpenAI gpt-4o-mini.
"""
import re
from typing import Callable, List, Optional

from core.transcriber import Subtitle


# System prompt baked-in as required
_SYSTEM_PROMPT = (
    "Mày là biên kịch dịch thuật phụ đề video ngắn. "
    "Hãy dịch danh sách câu sau sang tiếng Việt. "
    "Yêu cầu dịch thoát ý, tự nhiên, văn phong nói, "
    "câu dịch phải ngắn gọn súc tích để khớp thời gian video."
)

_NUMBERING = re.compile(r"^\s*\d+[\.\)]\s*")


class SubtitleTranslator:
    """Translates subtitle text in batches using OpenAI."""

    MODEL = "gpt-4o-mini"
    BATCH_SIZE = 30

    def __init__(self, api_key: str) -> None:
        self.api_key = api_key

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def translate_batch(
        self,
        subtitles: List[Subtitle],
        progress_callback: Optional[Callable[[str], None]] = None,
    ) -> List[Subtitle]:
        """Fill *sub.translated* for every subtitle and return the list."""
        try:
            from openai import OpenAI
        except ImportError:
            raise RuntimeError("Chưa cài openai.\nChạy: pip install openai")

        client = OpenAI(api_key=self.api_key)
        total = len(subtitles)

        for batch_start in range(0, total, self.BATCH_SIZE):
            batch = subtitles[batch_start : batch_start + self.BATCH_SIZE]
            end_idx = min(batch_start + self.BATCH_SIZE, total)

            if progress_callback:
                progress_callback(
                    f"🌐 Đang dịch... ({batch_start + 1}–{end_idx}/{total} câu)"
                )

            numbered = "\n".join(f"{i + 1}. {sub.text}" for i, sub in enumerate(batch))

            response = client.chat.completions.create(
                model=self.MODEL,
                temperature=0.3,
                messages=[
                    {"role": "system", "content": _SYSTEM_PROMPT},
                    {"role": "user", "content": numbered},
                ],
            )

            raw = response.choices[0].message.content or ""
            translations = [
                _NUMBERING.sub("", line).strip()
                for line in raw.splitlines()
                if line.strip()
            ]

            for i, sub in enumerate(batch):
                sub.translated = translations[i] if i < len(translations) else sub.text

        return subtitles
