"""
config.py — Persistent JSON configuration for Video Dubbing App.
"""
import json
from pathlib import Path
from typing import Any, List


class AppConfig:
    """Loads, saves and provides typed access to application settings."""

    CONFIG_DIR: Path = Path.home() / ".video_dubbing"
    CONFIG_FILE: Path = CONFIG_DIR / "config.json"
    HISTORY_FILE: Path = CONFIG_DIR / "history.json"

    DEFAULTS: dict = {
        "openai_api_key": "",
        "fpt_api_key": "",
        "whisper_model": "small",
        "default_voice": "[Edge] HoaiAn – Nữ Miền Nam",
        "output_dir": str(Path.home() / "Desktop" / "VideoDubbing_Output"),
        "original_volume": 10,   # percent (0-50)
        "dubbed_volume": 150,    # percent (100-200)
    }

    def __init__(self) -> None:
        self._data: dict = {}
        self._ensure_dirs()
        self.load()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _ensure_dirs(self) -> None:
        self.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        Path(self.DEFAULTS["output_dir"]).mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def load(self) -> None:
        if self.CONFIG_FILE.exists():
            try:
                with open(self.CONFIG_FILE, "r", encoding="utf-8") as fh:
                    saved = json.load(fh)
                self._data = {**self.DEFAULTS, **saved}
                return
            except (json.JSONDecodeError, IOError):
                pass
        self._data = self.DEFAULTS.copy()

    def save(self) -> None:
        try:
            with open(self.CONFIG_FILE, "w", encoding="utf-8") as fh:
                json.dump(self._data, fh, indent=2, ensure_ascii=False)
        except IOError as exc:
            print(f"[Config] Cannot save: {exc}")

    def get(self, key: str, default: Any = None) -> Any:
        return self._data.get(key, default if default is not None else self.DEFAULTS.get(key))

    def set(self, key: str, value: Any) -> None:
        self._data[key] = value
        self.save()

    def get_output_dir(self) -> Path:
        path = Path(self.get("output_dir"))
        path.mkdir(parents=True, exist_ok=True)
        return path

    # ------------------------------------------------------------------
    # History helpers
    # ------------------------------------------------------------------

    def add_history(self, entry: dict) -> None:
        history = self.load_history()
        history.insert(0, entry)
        history = history[:50]
        try:
            with open(self.HISTORY_FILE, "w", encoding="utf-8") as fh:
                json.dump(history, fh, indent=2, ensure_ascii=False)
        except IOError:
            pass

    def load_history(self) -> List[dict]:
        if self.HISTORY_FILE.exists():
            try:
                with open(self.HISTORY_FILE, "r", encoding="utf-8") as fh:
                    return json.load(fh)
            except (json.JSONDecodeError, IOError):
                pass
        return []
