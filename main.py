"""
main.py — Entry point for AI Video Dubbing Studio.

Run:
    python main.py
"""
import os
import sys

# Ensure the project root is importable regardless of cwd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# ---------------------------------------------------------------------------
# On Windows: refresh PATH from registry so FFmpeg/yt-dlp installed AFTER
# VS Code was opened are still found (winget adds to PATH but VS Code
# terminal inherits the old snapshot).
# ---------------------------------------------------------------------------
def _refresh_path_windows() -> None:
    if sys.platform != "win32":
        return
    try:
        import winreg
        parts = []
        for hive, sub in [
            (winreg.HKEY_LOCAL_MACHINE,
             r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
            (winreg.HKEY_CURRENT_USER,
             r"Environment"),
        ]:
            try:
                with winreg.OpenKey(hive, sub) as key:
                    val, _ = winreg.QueryValueEx(key, "PATH")
                    parts.append(val)
            except FileNotFoundError:
                pass
        if parts:
            new_path = ";".join(parts)
            os.environ["PATH"] = new_path
    except Exception:
        pass   # Non-fatal: fall back to inherited PATH


_refresh_path_windows()

# ---------------------------------------------------------------------------
# Fix Windows console encoding → Vietnamese print() không bị lỗi
# ---------------------------------------------------------------------------
import io as _io
if sys.platform == "win32" and hasattr(sys.stdout, "buffer"):
    sys.stdout = _io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = _io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

# ---------------------------------------------------------------------------
# Silence HuggingFace symlink warning (common on Windows without Dev Mode)
# ---------------------------------------------------------------------------
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

from ui.main_app import VideoDubbingApp


def main() -> None:
    app = VideoDubbingApp()
    app.run()


if __name__ == "__main__":
    main()
