"""
ui/config_view.py — API key and general settings panel.
"""
from pathlib import Path
from tkinter import filedialog

import customtkinter as ctk

from config import AppConfig


class ConfigView(ctk.CTkFrame):
    """Settings screen: OpenAI key, FPT.AI key, Whisper model size, output directory."""

    def __init__(self, parent: ctk.CTkFrame, config: AppConfig) -> None:
        super().__init__(parent, fg_color="transparent", corner_radius=0)
        self.config = config
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)
        self._openai_visible = False
        self._fpt_visible = False
        self._build()

    # ------------------------------------------------------------------
    # Layout
    # ------------------------------------------------------------------

    def _build(self) -> None:
        scroll = ctk.CTkScrollableFrame(self, fg_color="transparent")
        scroll.grid(row=0, column=0, sticky="nsew")
        scroll.grid_columnconfigure(0, weight=1)

        self._build_header(scroll, row=0)
        self._build_card(scroll, row=1, title="🔑  OpenAI API Key  (dùng để dịch phụ đề)",
                         builder=self._build_openai_section)
        self._build_card(scroll, row=2, title="🎤  FPT.AI API Key  (dùng để lồng tiếng giọng FPT)",
                         builder=self._build_fpt_section,
                         accent="#e67e22")
        self._build_card(scroll, row=3, title="🎙️  Nhận dạng giọng nói (Whisper)",
                         builder=self._build_whisper_section)
        self._build_card(scroll, row=4, title="📁  Thư mục xuất video",
                         builder=self._build_output_section)

        self._status_lbl = ctk.CTkLabel(scroll, text="",
                                         font=ctk.CTkFont(size=12))
        self._status_lbl.grid(row=5, column=0, pady=(4, 0))

        ctk.CTkButton(
            scroll,
            text="💾  Lưu cấu hình",
            height=46,
            font=ctk.CTkFont(size=14, weight="bold"),
            fg_color=("#1a6b3a", "#1a6b3a"),
            hover_color=("#218a49", "#218a49"),
            command=self._save,
        ).grid(row=6, column=0, padx=24, pady=(6, 24), sticky="ew")

    def _build_header(self, parent: ctk.CTkScrollableFrame, row: int) -> None:
        hdr = ctk.CTkFrame(parent, fg_color=("#2a2a5e", "#16213e"), corner_radius=12)
        hdr.grid(row=row, column=0, padx=20, pady=(20, 6), sticky="ew")

        ctk.CTkLabel(hdr, text="⚙️  Cấu hình hệ thống",
                     font=ctk.CTkFont(size=22, weight="bold"),
                     text_color="#4da6ff").pack(side="left", padx=20, pady=16)

        ctk.CTkLabel(hdr, text="Thiết lập API Keys và các thông số mặc định",
                     font=ctk.CTkFont(size=12), text_color="gray60").pack(
            side="right", padx=20)

    def _build_card(self, parent, row: int, title: str, builder,
                    accent: str = "#4da6ff") -> None:
        card = ctk.CTkFrame(parent, fg_color=("#ffffff", "#16213e"),
                            corner_radius=12, border_width=1,
                            border_color=("#d0d0e8", "#2a2a5e"))
        card.grid(row=row, column=0, padx=20, pady=6, sticky="ew")
        card.grid_columnconfigure(0, weight=1)

        # Title row with left colour stripe
        title_row = ctk.CTkFrame(card, fg_color="transparent")
        title_row.grid(row=0, column=0, padx=0, pady=(0, 0), sticky="ew")
        title_row.grid_columnconfigure(1, weight=1)

        ctk.CTkFrame(title_row, width=4, corner_radius=2,
                     fg_color=(accent, accent)).grid(
            row=0, column=0, padx=(12, 8), pady=(12, 6), sticky="ns")

        ctk.CTkLabel(title_row, text=title,
                     font=ctk.CTkFont(size=13, weight="bold"),
                     anchor="w").grid(row=0, column=1, pady=(12, 6), sticky="ew")

        ctk.CTkFrame(card, height=1,
                     fg_color=("#dde0ee", "#2a2a5e")).grid(
            row=1, column=0, padx=16, sticky="ew")

        builder(card, start_row=2)

    # ------------------------------------------------------------------
    # Section builders
    # ------------------------------------------------------------------

    def _build_openai_section(self, parent: ctk.CTkFrame, start_row: int) -> None:
        ctk.CTkLabel(parent, text="OpenAI API Key:",
                     font=ctk.CTkFont(size=11, weight="bold"),
                     anchor="w").grid(row=start_row, column=0,
                                      padx=16, pady=(10, 3), sticky="ew")

        row_f = ctk.CTkFrame(parent, fg_color="transparent")
        row_f.grid(row=start_row + 1, column=0, padx=16, pady=(0, 4), sticky="ew")
        row_f.grid_columnconfigure(0, weight=1)

        self._openai_entry = ctk.CTkEntry(row_f, placeholder_text="sk-…",
                                           show="•", height=38,
                                           font=ctk.CTkFont(size=12))
        self._openai_entry.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        if saved := self.config.get("openai_api_key", ""):
            self._openai_entry.insert(0, saved)

        ctk.CTkButton(row_f, text="👁", width=42, height=38,
                      fg_color=("#3a3a7e", "#252550"),
                      command=self._toggle_openai).grid(row=0, column=1)

        ctk.CTkLabel(parent,
                     text="💡  Lấy key tại platform.openai.com → API keys",
                     font=ctk.CTkFont(size=10), text_color="gray55",
                     anchor="w").grid(row=start_row + 2, column=0,
                                      padx=16, pady=(2, 12), sticky="ew")

    def _build_fpt_section(self, parent: ctk.CTkFrame, start_row: int) -> None:
        # Badge: FPT voices require this key
        badge_row = ctk.CTkFrame(parent, fg_color="transparent")
        badge_row.grid(row=start_row, column=0, padx=16, pady=(10, 4), sticky="ew")

        ctk.CTkLabel(badge_row,
                     text="  Bắt buộc khi dùng giọng [FPT]  ",
                     font=ctk.CTkFont(size=10, weight="bold"),
                     fg_color=("#e67e22", "#c0621a"),
                     text_color="white", corner_radius=4).pack(side="left")

        ctk.CTkLabel(badge_row,
                     text="   Giọng Edge miễn phí không cần key này",
                     font=ctk.CTkFont(size=10), text_color="gray55").pack(side="left", padx=8)

        # Key input row
        ctk.CTkLabel(parent, text="FPT.AI API Key:",
                     font=ctk.CTkFont(size=11, weight="bold"),
                     anchor="w").grid(row=start_row + 1, column=0,
                                      padx=16, pady=(4, 3), sticky="ew")

        row_f = ctk.CTkFrame(parent, fg_color="transparent")
        row_f.grid(row=start_row + 2, column=0, padx=16, pady=(0, 4), sticky="ew")
        row_f.grid_columnconfigure(0, weight=1)

        self._fpt_entry = ctk.CTkEntry(
            row_f,
            placeholder_text="Dán FPT.AI API Key vào đây…",
            show="•", height=38,
            font=ctk.CTkFont(size=12),
            border_color=("#e67e22", "#c0621a"),
        )
        self._fpt_entry.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        if saved := self.config.get("fpt_api_key", ""):
            self._fpt_entry.insert(0, saved)

        ctk.CTkButton(row_f, text="👁", width=42, height=38,
                      fg_color=("#8a4010", "#6a3008"),
                      hover_color=("#b05015", "#8a4010"),
                      command=self._toggle_fpt).grid(row=0, column=1)

        # Test button + status
        test_row = ctk.CTkFrame(parent, fg_color="transparent")
        test_row.grid(row=start_row + 3, column=0, padx=16, pady=(4, 0), sticky="ew")

        self._fpt_test_lbl = ctk.CTkLabel(test_row, text="",
                                           font=ctk.CTkFont(size=10))
        self._fpt_test_lbl.pack(side="left")

        ctk.CTkButton(test_row, text="🧪 Kiểm tra key",
                      width=130, height=30,
                      font=ctk.CTkFont(size=11),
                      fg_color=("#7a3a10", "#5a2a08"),
                      hover_color=("#a04c14", "#7a3a10"),
                      command=self._test_fpt_key).pack(side="right")

        # Help link
        ctk.CTkLabel(parent,
                     text="💡  Đăng ký key miễn phí tại console.fpt.ai → TTS API",
                     font=ctk.CTkFont(size=10), text_color="gray55",
                     anchor="w").grid(row=start_row + 4, column=0,
                                      padx=16, pady=(4, 12), sticky="ew")

    def _build_whisper_section(self, parent: ctk.CTkFrame, start_row: int) -> None:
        ctk.CTkLabel(parent, text="Kích thước mô hình Whisper (ảnh hưởng tốc độ & độ chính xác):",
                     font=ctk.CTkFont(size=11, weight="bold"),
                     anchor="w").grid(row=start_row, column=0,
                                      padx=16, pady=(10, 5), sticky="ew")

        model_map = {
            "tiny":     ("Tiny     ~75 MB  — nhanh nhất, ít chính xác",    "gray55"),
            "base":     ("Base    ~145 MB  — nhanh, chính xác trung bình",  "gray55"),
            "small":    ("Small   ~488 MB  — cân bằng  ★ Khuyên dùng",     "#4CAF50"),
            "medium":   ("Medium  ~1.5 GB  — chậm hơn, chính xác hơn",     "#e67e22"),
            "large-v2": ("Large-v2 ~3 GB   — ⚠️ Rất chậm/nặng, tải lần "
                         "đầu mất 10-20 phút!",                             "#e74c3c"),
        }
        self._whisper_var = ctk.StringVar(value=self.config.get("whisper_model", "small"))
        self._whisper_combo = ctk.CTkComboBox(
            parent,
            values=list(model_map.keys()),
            variable=self._whisper_var,
            height=36,
            font=ctk.CTkFont(size=12),
            state="readonly",
        )
        self._whisper_combo.grid(row=start_row + 1, column=0,
                                  padx=16, pady=(0, 4), sticky="w")

        # Description label + colour warning
        desc_text, desc_color = model_map.get(self._whisper_var.get(), ("", "gray55"))
        self._model_desc = ctk.CTkLabel(
            parent, text=desc_text,
            font=ctk.CTkFont(size=10), text_color=desc_color,
            anchor="w", wraplength=480,
        )
        self._model_desc.grid(row=start_row + 2, column=0,
                               padx=16, pady=(0, 12), sticky="ew")

        def _on_model_change(val: str) -> None:
            txt, col = model_map.get(val, ("", "gray55"))
            self._model_desc.configure(text=txt, text_color=col)

        self._whisper_combo.configure(command=_on_model_change)

    def _build_output_section(self, parent: ctk.CTkFrame, start_row: int) -> None:
        ctk.CTkLabel(parent, text="Thư mục lưu video đã lồng tiếng:",
                     font=ctk.CTkFont(size=11, weight="bold"),
                     anchor="w").grid(row=start_row, column=0,
                                      padx=16, pady=(10, 5), sticky="ew")

        row_f = ctk.CTkFrame(parent, fg_color="transparent")
        row_f.grid(row=start_row + 1, column=0, padx=16, pady=(0, 14), sticky="ew")
        row_f.grid_columnconfigure(0, weight=1)

        self._outdir_entry = ctk.CTkEntry(row_f, height=36,
                                           font=ctk.CTkFont(size=11))
        self._outdir_entry.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        self._outdir_entry.insert(0, self.config.get("output_dir", ""))

        ctk.CTkButton(row_f, text="📂 Chọn", width=80, height=36,
                      command=self._pick_dir).grid(row=0, column=1)

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    def _toggle_openai(self) -> None:
        self._openai_visible = not self._openai_visible
        self._openai_entry.configure(show="" if self._openai_visible else "•")

    def _toggle_fpt(self) -> None:
        self._fpt_visible = not self._fpt_visible
        self._fpt_entry.configure(show="" if self._fpt_visible else "•")

    def _test_fpt_key(self) -> None:
        """Quick smoke-test: POST a short text to FPT.AI and check for error=0."""
        key = self._fpt_entry.get().strip()
        if not key:
            self._fpt_test_lbl.configure(text="⚠️  Nhập key trước khi kiểm tra",
                                          text_color="#e67e22")
            return

        self._fpt_test_lbl.configure(text="🔄 Đang kiểm tra…", text_color="gray60")
        self.update_idletasks()

        import threading
        threading.Thread(target=self._do_fpt_test, args=(key,), daemon=True).start()

    def _do_fpt_test(self, key: str) -> None:
        import urllib.request, urllib.error, json as _json
        try:
            body = "Xin chào".encode("utf-8")
            headers = {"api-key": key, "voice": "lannhi",
                       "speed": "", "Content-Type": "text/plain; charset=utf-8"}
            req = urllib.request.Request(
                "https://api.fpt.ai/hmi/tts/v5",
                data=body, headers=headers, method="POST"
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = _json.loads(resp.read())

            if data.get("error", -1) == 0:
                self.after(0, lambda: self._fpt_test_lbl.configure(
                    text="✅  Key hợp lệ!", text_color="#4CAF50"))
            else:
                msg = data.get("message", str(data))
                self.after(0, lambda m=msg: self._fpt_test_lbl.configure(
                    text=f"❌  {m}", text_color="#e74c3c"))

        except urllib.error.HTTPError as exc:
            code = exc.code
            self.after(0, lambda c=code: self._fpt_test_lbl.configure(
                text=f"❌  HTTP {c} – Key sai hoặc hết hạn", text_color="#e74c3c"))
        except Exception as exc:
            self.after(0, lambda e=str(exc): self._fpt_test_lbl.configure(
                text=f"❌  {e}", text_color="#e74c3c"))

    def _pick_dir(self) -> None:
        path = filedialog.askdirectory(title="Chọn thư mục xuất video")
        if path:
            self._outdir_entry.delete(0, "end")
            self._outdir_entry.insert(0, path)

    def _save(self) -> None:
        self.config.set("openai_api_key", self._openai_entry.get().strip())
        self.config.set("fpt_api_key",    self._fpt_entry.get().strip())
        self.config.set("whisper_model",  self._whisper_var.get())
        out_dir = self._outdir_entry.get().strip()
        self.config.set("output_dir", out_dir)
        try:
            Path(out_dir).mkdir(parents=True, exist_ok=True)
        except OSError:
            pass

        self._status_lbl.configure(text="✅  Đã lưu cấu hình!", text_color="#4CAF50")
        self.after(3000, lambda: self._status_lbl.configure(text=""))
