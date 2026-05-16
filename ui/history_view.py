"""
ui/history_view.py — Lists previously exported videos.
"""
from datetime import datetime

import customtkinter as ctk

from config import AppConfig


class HistoryView(ctk.CTkFrame):
    """Scrollable list of past dubbing projects."""

    def __init__(self, parent: ctk.CTkFrame, config: AppConfig) -> None:
        super().__init__(parent, fg_color="transparent", corner_radius=0)
        self.config = config
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)
        self._build()

    # ------------------------------------------------------------------
    # Layout
    # ------------------------------------------------------------------

    def _build(self) -> None:
        # Header bar
        hdr = ctk.CTkFrame(self, fg_color=("#2a2a5e", "#16213e"), corner_radius=12)
        hdr.grid(row=0, column=0, padx=20, pady=(20, 8), sticky="ew")

        ctk.CTkLabel(hdr, text="📋  Lịch sử xử lý",
                     font=ctk.CTkFont(size=22, weight="bold"),
                     text_color="#4da6ff").pack(side="left", padx=20, pady=14)

        ctk.CTkButton(hdr, text="🔄 Làm mới", width=100, height=32,
                      fg_color=("#3a3a7e", "#252550"),
                      command=self._reload).pack(side="right", padx=16)

        # Scrollable list
        self._scroll = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self._scroll.grid(row=1, column=0, sticky="nsew", padx=20, pady=(0, 20))
        self._scroll.grid_columnconfigure(0, weight=1)

        self._reload()

    # ------------------------------------------------------------------
    # Data loading
    # ------------------------------------------------------------------

    def _reload(self) -> None:
        for w in self._scroll.winfo_children():
            w.destroy()

        history = self.config.load_history()

        if not history:
            ctk.CTkLabel(
                self._scroll,
                text="Chưa có lịch sử nào.\nHãy tạo dự án mới đầu tiên!",
                font=ctk.CTkFont(size=14),
                text_color="gray50",
            ).grid(row=0, column=0, pady=80)
            return

        for idx, entry in enumerate(history):
            self._add_row(idx, entry)

    def _add_row(self, row: int, entry: dict) -> None:
        card = ctk.CTkFrame(
            self._scroll,
            fg_color=("#ffffff", "#1e1e3e"),
            corner_radius=8,
            border_width=1,
            border_color=("#d0d0e8", "#2a2a5e"),
        )
        card.grid(row=row, column=0, sticky="ew", pady=4)
        card.grid_columnconfigure(1, weight=1)

        # Date badge
        try:
            dt = datetime.fromisoformat(entry.get("timestamp", ""))
            date_str = dt.strftime("%d/%m/%Y\n%H:%M")
        except ValueError:
            date_str = "—"

        ctk.CTkLabel(card, text=date_str,
                     font=ctk.CTkFont(size=10), width=70,
                     text_color="gray55", justify="center").grid(
            row=0, column=0, rowspan=2, padx=10, pady=10)

        # Source path (truncated)
        src = entry.get("source", "")
        if len(src) > 85:
            src = "…" + src[-82:]
        ctk.CTkLabel(card, text=f"📥  {src}",
                     font=ctk.CTkFont(size=11),
                     text_color="gray60", anchor="w").grid(
            row=0, column=1, padx=6, pady=(8, 2), sticky="ew")

        # Output path (truncated)
        out = entry.get("output", "")
        if len(out) > 85:
            out = "…" + out[-82:]
        ctk.CTkLabel(card, text=f"📤  {out}",
                     font=ctk.CTkFont(size=11, weight="bold"),
                     anchor="w").grid(
            row=1, column=1, padx=6, pady=(2, 8), sticky="ew")

        # Subtitle count badge
        n = entry.get("subtitle_count", 0)
        ctk.CTkLabel(card, text=f"{n}\ncâu",
                     font=ctk.CTkFont(size=10), width=52,
                     fg_color=("#3a3a7e", "#252550"),
                     text_color="white",
                     corner_radius=6).grid(
            row=0, column=2, rowspan=2, padx=10, pady=10)
