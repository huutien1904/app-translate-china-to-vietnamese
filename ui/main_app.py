"""
ui/main_app.py — Root CTk window with dark sidebar and view-switcher.
"""
import traceback
import customtkinter as ctk

from config import AppConfig
from ui.config_view import ConfigView
from ui.history_view import HistoryView
from ui.new_project_view import NewProjectView


class VideoDubbingApp:
    """
    Application shell.

    Structure
    ---------
    root (CTk)
    ├── sidebar (CTkFrame, fixed 220 px)  — navigation
    └── content (CTkFrame, expands)       — swapped views
    """

    TITLE = "AI Video Dubbing Studio"
    GEOMETRY = "1300x820"
    MIN_W, MIN_H = 1100, 700
    SIDEBAR_W = 220

    # view registry: key → (label, emoji, creator class)
    _VIEWS = {
        "new_project": ("Dự án mới",   "✨", NewProjectView),
        "config":      ("Cấu hình API", "⚙️", ConfigView),
        "history":     ("Lịch sử",      "📋", HistoryView),
    }

    def __init__(self) -> None:
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.config = AppConfig()
        self.root = ctk.CTk()
        self.root.report_callback_exception = self._handle_tk_exception
        self._active_view: str = ""
        self._nav_btns: dict[str, ctk.CTkButton] = {}
        self._view_cache: dict[str, ctk.CTkFrame] = {}

        self._setup_window()
        self._build_sidebar()
        self._build_content()
        self._show("new_project")

    # ------------------------------------------------------------------
    # Window setup
    # ------------------------------------------------------------------

    def _setup_window(self) -> None:
        self.root.title(self.TITLE)
        self.root.geometry(self.GEOMETRY)
        self.root.minsize(self.MIN_W, self.MIN_H)
        self.root.grid_rowconfigure(0, weight=1)
        self.root.grid_columnconfigure(1, weight=1)

    # ------------------------------------------------------------------
    # Sidebar
    # ------------------------------------------------------------------

    def _build_sidebar(self) -> None:
        sb = ctk.CTkFrame(self.root, width=self.SIDEBAR_W, corner_radius=0,
                          fg_color=("#12122a", "#0a0a18"))
        sb.grid(row=0, column=0, sticky="nsew")
        sb.grid_propagate(False)
        sb.grid_columnconfigure(0, weight=1)
        sb.grid_rowconfigure(10, weight=1)

        # Logo block
        logo = ctk.CTkFrame(sb, fg_color="transparent")
        logo.grid(row=0, column=0, padx=14, pady=(22, 10), sticky="ew")

        ctk.CTkLabel(logo, text="🎬", font=ctk.CTkFont(size=36)).pack()
        ctk.CTkLabel(logo, text="AI Dubbing Studio",
                     font=ctk.CTkFont(size=13, weight="bold"),
                     text_color="#4da6ff").pack(pady=(2, 0))
        ctk.CTkLabel(logo, text="Lồng tiếng tự động bằng AI",
                     font=ctk.CTkFont(size=9), text_color="gray45").pack()

        # Divider
        ctk.CTkFrame(sb, height=1, fg_color=("#252545", "#1a1a32")).grid(
            row=1, column=0, padx=14, pady=8, sticky="ew")

        # Navigation buttons
        for row, (key, (label, emoji, _)) in enumerate(self._VIEWS.items(), start=2):
            btn = ctk.CTkButton(
                sb,
                text=f"{emoji}   {label}",
                anchor="w",
                height=44,
                corner_radius=8,
                font=ctk.CTkFont(size=13),
                fg_color="transparent",
                hover_color=("#252560", "#18183a"),
                text_color=("gray85", "gray75"),
                command=lambda k=key: self._show(k),
            )
            btn.grid(row=row, column=0, padx=10, pady=3, sticky="ew")
            self._nav_btns[key] = btn

        # Version footer
        ctk.CTkLabel(sb, text="v1.0.0  •  Python + customtkinter",
                     font=ctk.CTkFont(size=9), text_color="gray35").grid(
            row=11, column=0, padx=14, pady=14, sticky="sw")

    # ------------------------------------------------------------------
    # Content area
    # ------------------------------------------------------------------

    def _build_content(self) -> None:
        self._content = ctk.CTkFrame(self.root, corner_radius=0,
                                      fg_color=("#f0f0f8", "#12121e"))
        self._content.grid(row=0, column=1, sticky="nsew")
        self._content.grid_rowconfigure(0, weight=1)
        self._content.grid_columnconfigure(0, weight=1)

    # ------------------------------------------------------------------
    # View switching
    # ------------------------------------------------------------------

    def _show(self, key: str) -> None:
        # Hide current
        if self._active_view and self._active_view in self._view_cache:
            self._view_cache[self._active_view].grid_remove()

        # Update nav button highlight
        for k, btn in self._nav_btns.items():
            if k == key:
                btn.configure(fg_color=("#2e2e7e", "#1e1e55"), text_color="white")
            else:
                btn.configure(fg_color="transparent", text_color=("gray85", "gray75"))

        # Create view on first visit
        if key not in self._view_cache:
            _, _, ViewClass = self._VIEWS[key]
            view = ViewClass(self._content, self.config)
            view.grid(row=0, column=0, sticky="nsew")
            self._view_cache[key] = view

        self._view_cache[key].grid()
        self._active_view = key

    # ------------------------------------------------------------------
    # Tkinter exception handler
    # ------------------------------------------------------------------

    @staticmethod
    def _handle_tk_exception(exc_type, exc_val, exc_tb) -> None:
        # Suppress customtkinter scaling bug (ZeroDivisionError in _reverse_widget_scaling)
        if isinstance(exc_val, ZeroDivisionError):
            return
        traceback.print_exception(exc_type, exc_val, exc_tb)

    # ------------------------------------------------------------------
    # Entry point
    # ------------------------------------------------------------------

    def run(self) -> None:
        self.root.mainloop()
