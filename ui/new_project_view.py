"""
ui/new_project_view.py — Unified one-click workflow with checklist + embedded video preview.
"""
import os, queue, subprocess, sys, threading, traceback
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Dict, List, Optional

import customtkinter as ctk
from PIL import Image

from config import AppConfig
from core.downloader import PLATFORMS, VideoDownloader
from core.ffmpeg_utils import FFmpegProcessor
from core.transcriber import AudioTranscriber, Subtitle
from core.translator import SubtitleTranslator
from core.tts_engine import ALL_VOICE_LABELS, FPT_VOICE_LABELS, create_engine

try:
    import av as _av
    _HAS_AV = True
except ImportError:
    _HAS_AV = False

# ---------------------------------------------------------------------------
# Task definitions
# ---------------------------------------------------------------------------
_TASKS = [
    ("scan",      "🎙️", "Quét giọng nói → Lấy text gốc",       "Faster-Whisper nhận dạng tiếng Trung"),
    ("translate", "🌐", "Dịch text sang tiếng Việt",            "GPT-4o-mini dịch tự nhiên, văn phong nói"),
    ("tts",       "🔊", "Tổng hợp giọng nói AI (TTS)",           "Microsoft Edge TTS / FPT.AI Neural"),
    ("render",    "🎬", "Ghép phụ đề & lồng tiếng vào video",   "FFmpeg mix audio + burn subtitles"),
]

_STATE = {
    "pending": ("gray40",  "  ⬜ Chờ   ", "gray60",    "gray45",    "gray50"),
    "running": ("#4da6ff", "  ⏳ Đang..","#2a6aaa",   "#1a4a8a",   "#4da6ff"),
    "done":    ("#4CAF50", "  ✅ Xong  ", "#2a8a3a",   "#1a6a2a",   "#4CAF50"),
    "error":   ("#e74c3c", "  ❌ Lỗi   ", "#c03020",   "#902010",   "#e74c3c"),
    "skip":    ("gray50",  "  ⏭ Bỏ qua","gray55",    "gray40",    "gray50"),
}
_SPIN = ["⠋","⠙","⠹","⠸","⠼","⠴","⠦","⠧","⠇","⠏"]


# ---------------------------------------------------------------------------
# _TaskRow
# ---------------------------------------------------------------------------
class _TaskRow(ctk.CTkFrame):
    def __init__(self, parent, num, icon, label, hint):
        super().__init__(parent, fg_color=("#f5f5ff","#1e1e40"),
                         corner_radius=8, border_width=1,
                         border_color=("gray80","#2a2a5e"))
        self.grid_columnconfigure(1, weight=1)
        self._state = "pending"
        self._si = 0

        self._dot = ctk.CTkLabel(self, text="●", width=14,
                                  font=ctk.CTkFont(size=16), text_color="gray40")
        self._dot.grid(row=0, column=0, padx=(10,6), pady=8, rowspan=2, sticky="ns")

        ctk.CTkLabel(self, text=f"  {num}.  {icon}   {label}",
                     font=ctk.CTkFont(size=12, weight="bold"), anchor="w").grid(
            row=0, column=1, padx=4, pady=(8,0), sticky="ew")

        self._hint = ctk.CTkLabel(self, text=f"     {hint}",
                                   font=ctk.CTkFont(size=10),
                                   text_color="gray50", anchor="w")
        self._hint.grid(row=1, column=1, padx=4, pady=(0,8), sticky="ew")

        self._badge = ctk.CTkLabel(self, text="  ⬜ Chờ   ",
                                    font=ctk.CTkFont(size=10, weight="bold"),
                                    width=92, fg_color=("gray60","gray45"),
                                    text_color="white", corner_radius=4)
        self._badge.grid(row=0, column=2, padx=(4,10), rowspan=2)

    def set_state(self, state: str, detail: str = "") -> None:
        self._state = state
        dc, bt, bl, bd, hc = _STATE.get(state, _STATE["pending"])
        self._dot.configure(text_color=dc)
        self._badge.configure(text=bt, fg_color=(bl, bd))
        if detail:
            self._hint.configure(text=f"     {detail}", text_color=hc)
        if state == "running":
            self._si = 0
            self._spin()

    def set_hint(self, text: str, color: str = "#4da6ff") -> None:
        self._hint.configure(text=f"     {text}", text_color=color)

    def _spin(self) -> None:
        if self._state != "running":
            return
        self._badge.configure(text=f"  {_SPIN[self._si % 10]} Đang...")
        self._si += 1
        self.after(120, self._spin)


# ---------------------------------------------------------------------------
# _VideoPreviewWidget
# ---------------------------------------------------------------------------
class _VideoPreviewWidget(ctk.CTkFrame):
    _PLACEHOLDER = "🎬   Video sẽ tự phát ở đây sau khi hoàn thành"

    def __init__(self, parent):
        super().__init__(parent, fg_color="#0a0a0a", corner_radius=10)
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self._path: Optional[Path] = None
        self._playing = False
        self._q: queue.Queue = queue.Queue(maxsize=4)
        self._fps = 30.0
        self._photo = None

        self._img_lbl = ctk.CTkLabel(self, text=self._PLACEHOLDER,
                                     font=ctk.CTkFont(size=14),
                                     text_color="gray45", fg_color="#0a0a0a")
        self._img_lbl.grid(row=0, column=0, sticky="nsew")

        ctrl = ctk.CTkFrame(self, fg_color="#111", corner_radius=0, height=46)
        ctrl.grid(row=1, column=0, sticky="ew")
        ctrl.grid_columnconfigure(3, weight=1)

        self._pb = ctk.CTkButton(ctrl, text="▶  Phát", width=88, height=32,
                                  font=ctk.CTkFont(size=12),
                                  fg_color=("#1a6a9a","#0d4870"),
                                  hover_color=("#1a8ac0","#1a6090"),
                                  command=self.toggle, state="disabled")
        self._pb.grid(row=0, column=0, padx=(8,4), pady=7)

        self._sb = ctk.CTkButton(ctrl, text="⏹", width=38, height=32,
                                  fg_color=("#555","#333"),
                                  command=self.stop, state="disabled")
        self._sb.grid(row=0, column=1, padx=4, pady=7)

        self._ab = ctk.CTkButton(ctrl, text="🔊  Phát có âm thanh (ffplay)",
                                  width=210, height=32, font=ctk.CTkFont(size=11),
                                  fg_color=("#2a6a2a","#1a5020"),
                                  hover_color=("#3a8a3a","#2a7030"),
                                  command=self._play_sound, state="disabled")
        self._ab.grid(row=0, column=2, padx=4, pady=7)

        self._fb = ctk.CTkButton(ctrl, text="📂  Thư mục", width=110, height=32,
                                  font=ctk.CTkFont(size=11),
                                  fg_color=("#3a3a7e","#252550"),
                                  command=self._open_folder, state="disabled")
        self._fb.grid(row=0, column=4, padx=(4,8), pady=7)

    def load_and_play(self, path: Path) -> None:
        self._path = path
        self._playing = False
        while not self._q.empty():
            try: self._q.get_nowait()
            except: pass

        self._ab.configure(state="normal")
        self._fb.configure(state="normal")

        if _HAS_AV:
            self._pb.configure(state="normal", text="⏸  Dừng")
            self._sb.configure(state="normal")
            self._playing = True
            threading.Thread(target=self._decode, daemon=True).start()
            self._show_frame()
        else:
            self._img_lbl.configure(
                text="PyAV chưa cài — dùng '🔊 Phát có âm thanh' để xem",
                image=None)

    def toggle(self) -> None:
        if self._playing: self.pause()
        else: self.play()

    def play(self) -> None:
        if not self._path: return
        self._playing = True
        self._pb.configure(text="⏸  Dừng")
        threading.Thread(target=self._decode, daemon=True).start()
        self._show_frame()

    def pause(self) -> None:
        self._playing = False
        self._pb.configure(text="▶  Phát")

    def stop(self) -> None:
        self._playing = False
        self._pb.configure(text="▶  Phát")
        self._img_lbl.configure(image=None, text=self._PLACEHOLDER)
        self._photo = None

    def _decode(self) -> None:
        if not _HAS_AV or not self._path: return
        try:
            import av
            c = av.open(str(self._path))
            vs = c.streams.video[0]
            vs.thread_type = "AUTO"
            self._fps = float(vs.average_rate) or 30.0
            while self._playing:
                c.seek(0)
                for frame in c.decode(video=0):
                    if not self._playing: return
                    try: self._q.put(frame.to_image(), timeout=0.5)
                    except queue.Full: pass
            c.close()
        except Exception as e:
            print(f"[VideoPlayer] {e}")

    def _show_frame(self) -> None:
        if not self._playing: return
        try:
            img: Image.Image = self._q.get_nowait()
            w = max(self._img_lbl.winfo_width(), 320)
            h = max(self._img_lbl.winfo_height(), 180)
            img.thumbnail((w, h), Image.BILINEAR)
            photo = ctk.CTkImage(light_image=img, dark_image=img,
                                  size=(img.width, img.height))
            self._img_lbl.configure(image=photo, text="")
            self._photo = photo
        except queue.Empty:
            pass
        self.after(int(1000 / max(self._fps, 1)), self._draw)

    def _play_sound(self) -> None:
        if self._path and self._path.exists():
            FFmpegProcessor.open_preview(self._path)

    def _open_folder(self) -> None:
        if not self._path: return
        d = str(self._path.parent)
        if sys.platform == "win32": os.startfile(d)
        elif sys.platform == "darwin": subprocess.run(["open", d], check=False)
        else: subprocess.run(["xdg-open", d], check=False)


# ---------------------------------------------------------------------------
# NewProjectView
# ---------------------------------------------------------------------------
class NewProjectView(ctk.CTkFrame):
    def __init__(self, parent, config: AppConfig):
        super().__init__(parent, fg_color="transparent", corner_radius=0)
        self.config = config
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self._video_path: Optional[Path] = None
        self._work_dir: Optional[Path] = None
        self._subtitles: List[Subtitle] = []
        self._trans_entries: List[ctk.CTkEntry] = []
        self._output_path: Optional[Path] = None
        self._busy = False
        self._task_rows: Dict[str, _TaskRow] = {}
        self._resume_event = threading.Event()

        self._build()

    # ── Layout ────────────────────────────────────────────────────────────

    def _build(self) -> None:
        sc = ctk.CTkScrollableFrame(self, fg_color="transparent",
                                     scrollbar_button_color=("#3a3a7e","#252550"))
        sc.grid(row=0, column=0, sticky="nsew")
        sc.grid_columnconfigure(0, weight=1)
        self._sc = sc

        self._build_header(sc, 0)
        self._build_input(sc, 1)
        self._build_middle(sc, 2)
        self._build_subtitle_card(sc, 3)
        self._build_player_card(sc, 4)

    def _build_header(self, p, row):
        h = ctk.CTkFrame(p, fg_color=("#2a2a5e","#16213e"), corner_radius=12)
        h.grid(row=row, column=0, padx=18, pady=(14,4), sticky="ew")
        ctk.CTkLabel(h, text="✨  Dự án lồng tiếng mới",
                     font=ctk.CTkFont(size=21, weight="bold"),
                     text_color="#4da6ff").pack(side="left", padx=20, pady=12)
        ctk.CTkLabel(h, text=datetime.now().strftime("%d/%m/%Y  %H:%M"),
                     font=ctk.CTkFont(size=11), text_color="gray55").pack(side="right", padx=16)

    def _build_input(self, p, row):
        card = ctk.CTkFrame(p, fg_color=("#fff","#16213e"), corner_radius=12,
                            border_width=1, border_color=("#d0d0e8","#2a2a5e"))
        card.grid(row=row, column=0, padx=18, pady=4, sticky="ew")
        card.grid_columnconfigure(0, weight=1)

        ur = ctk.CTkFrame(card, fg_color="transparent")
        ur.grid(row=0, column=0, padx=12, pady=(12,4), sticky="ew")
        ur.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(ur, text="🔗 Link/File:", font=ctk.CTkFont(size=12, weight="bold"),
                     width=100, anchor="w").grid(row=0, column=0, padx=(0,8))

        self._url_entry = ctk.CTkEntry(
            ur, height=38, font=ctk.CTkFont(size=12),
            placeholder_text="Dán URL / share-text Douyin / TikTok…")
        self._url_entry.grid(row=0, column=1, sticky="ew", padx=(0,8))
        self._url_entry.bind("<<Paste>>", lambda e: self.after(50, self._auto_url))
        self._url_entry.bind("<KeyRelease>", lambda e: self.after(50, self._auto_url))

        ctk.CTkButton(ur, text="📂 Chọn File", width=110, height=38,
                      fg_color=("#3a3a7e","#252550"), hover_color=("#4a4a9e","#3a3a7a"),
                      command=self._pick_file).grid(row=0, column=2)

        pr = ctk.CTkFrame(card, fg_color="transparent")
        pr.grid(row=1, column=0, padx=12, pady=(2,4), sticky="ew")
        pr.grid_columnconfigure(2, weight=1)

        ctk.CTkLabel(pr, text="🌐 Nền tảng:", font=ctk.CTkFont(size=11, weight="bold"),
                     width=100, anchor="w").grid(row=0, column=0, padx=(0,8))
        self._plat_var = ctk.StringVar(value=list(PLATFORMS.keys())[0])
        ctk.CTkComboBox(pr, values=list(PLATFORMS.keys()), variable=self._plat_var,
                        height=32, width=210, font=ctk.CTkFont(size=11),
                        state="readonly").grid(row=0, column=1, padx=(0,12))
        self._url_lbl = ctk.CTkLabel(pr, text="", font=ctk.CTkFont(size=10),
                                      text_color="#4CAF50", anchor="w")
        self._url_lbl.grid(row=0, column=2, sticky="ew")

        self._file_lbl = ctk.CTkLabel(card, text="", font=ctk.CTkFont(size=11),
                                       text_color="#4da6ff", anchor="w")
        self._file_lbl.grid(row=2, column=0, padx=16, pady=(0,4), sticky="ew")

        self._start_btn = ctk.CTkButton(
            card,
            text="🚀   BẮT ĐẦU TOÀN BỘ  ( Quét → Dịch → TTS → Xuất video )",
            height=56, font=ctk.CTkFont(size=15, weight="bold"),
            fg_color=("#1a6b9a","#0d4870"), hover_color=("#1a8ac0","#1a6090"),
            command=self._start_all)
        self._start_btn.grid(row=3, column=0, padx=12, pady=(4,12), sticky="ew")

    def _build_middle(self, p, row):
        mid = ctk.CTkFrame(p, fg_color="transparent")
        mid.grid(row=row, column=0, padx=18, pady=4, sticky="ew")
        mid.grid_columnconfigure(0, weight=0, minsize=295)
        mid.grid_columnconfigure(1, weight=1)

        left = ctk.CTkFrame(mid, fg_color=("#fff","#16213e"), corner_radius=12,
                            border_width=1, border_color=("#d0d0e8","#2a2a5e"))
        left.grid(row=0, column=0, sticky="nsew", padx=(0,8))
        left.grid_columnconfigure(0, weight=1)
        self._build_checklist(left)
        self._build_config(left)

        right = ctk.CTkFrame(mid, fg_color=("#fff","#16213e"), corner_radius=12,
                             border_width=1, border_color=("#d0d0e8","#2a2a5e"))
        right.grid(row=0, column=1, sticky="nsew")
        right.grid_columnconfigure(0, weight=1)
        right.grid_rowconfigure(1, weight=1)
        self._build_right_panel(right)

    def _build_checklist(self, p):
        ctk.CTkLabel(p, text="📋  Tiến trình xử lý",
                     font=ctk.CTkFont(size=13, weight="bold"), anchor="w").grid(
            row=0, column=0, padx=14, pady=(12,6), sticky="ew")

        for i, (tid, icon, label, hint) in enumerate(_TASKS, 1):
            row = _TaskRow(p, i, icon, label, hint)
            row.grid(row=i, column=0, padx=10, pady=3, sticky="ew")
            self._task_rows[tid] = row

        self._continue_btn = ctk.CTkButton(
            p, text="▶  Tiếp tục lồng tiếng",
            height=36, font=ctk.CTkFont(size=12, weight="bold"),
            fg_color=("#1a8a3a","#156030"), hover_color=("#20a848","#1a7838"),
            command=self._resume)
        # shown at row=6 only when paused

        self._pause_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(p, text="⏸ Dừng sau khi dịch để sửa phụ đề",
                        variable=self._pause_var, font=ctk.CTkFont(size=10),
                        checkbox_width=16, checkbox_height=16).grid(
            row=7, column=0, padx=14, pady=(8,4), sticky="w")

        ctk.CTkFrame(p, height=1, fg_color=("#d0d0e8","#2a2a5e")).grid(
            row=8, column=0, padx=14, pady=4, sticky="ew")

    def _build_config(self, p):
        ctk.CTkLabel(p, text="⚙️  Cấu hình lồng tiếng",
                     font=ctk.CTkFont(size=12, weight="bold"), anchor="w").grid(
            row=9, column=0, padx=14, pady=(6,4), sticky="ew")

        ctk.CTkLabel(p, text="Giọng lồng tiếng:", font=ctk.CTkFont(size=11), anchor="w").grid(
            row=10, column=0, padx=14, pady=(0,3), sticky="ew")
        self._voice_var = ctk.StringVar(value=ALL_VOICE_LABELS[0])
        ctk.CTkComboBox(p, values=ALL_VOICE_LABELS, variable=self._voice_var,
                        height=32, font=ctk.CTkFont(size=10), state="readonly",
                        command=self._on_voice).grid(
            row=11, column=0, padx=14, pady=(0,3), sticky="ew")
        self._voice_warn = ctk.CTkLabel(p, text="", font=ctk.CTkFont(size=9),
                                         text_color="#e67e22", anchor="w", wraplength=255)
        self._voice_warn.grid(row=12, column=0, padx=14, sticky="ew")

        # Volume sliders
        for r, (lbl, attr, default, lo, hi, steps) in enumerate([
            ("🎵 Âm gốc:", "_ov", 10, 0, 50, 50),
            ("🔊 Giọng AI:", "_dv", 150, 100, 200, 100),
        ], start=13):
            fr = ctk.CTkFrame(p, fg_color="transparent")
            fr.grid(row=r*2-13+13, column=0, padx=14, pady=(4,0), sticky="ew")
            fr.grid_columnconfigure(0, weight=1)
            ctk.CTkLabel(fr, text=lbl, font=ctk.CTkFont(size=10), anchor="w").grid(row=0, column=0, sticky="w")
            lbl_w = ctk.CTkLabel(fr, text=f"{default}%", font=ctk.CTkFont(size=10), width=40)
            lbl_w.grid(row=0, column=1)
            sl = ctk.CTkSlider(p, from_=lo, to=hi, number_of_steps=steps, height=16,
                               command=lambda v, lw=lbl_w: lw.configure(text=f"{int(v)}%"))
            sl.set(default)
            sl.grid(row=r*2-13+14, column=0, padx=14, pady=(0,4), sticky="ew")
            setattr(self, attr + "_slider", sl)

        self._burn_var = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(p, text="📝 Ghép phụ đề tiếng Việt vào video",
                        variable=self._burn_var, font=ctk.CTkFont(size=10),
                        checkbox_width=16, checkbox_height=16).grid(
            row=18, column=0, padx=14, pady=(6,14), sticky="w")

    def _build_right_panel(self, p):
        ctk.CTkLabel(p, text="📄  Danh sách phụ đề  (cột dịch có thể sửa trực tiếp)",
                     font=ctk.CTkFont(size=12, weight="bold"), anchor="w").grid(
            row=0, column=0, padx=14, pady=(12,6), sticky="ew")

        hdr = ctk.CTkFrame(p, fg_color=("#e0e0f0","#252550"), corner_radius=6)
        hdr.grid(row=1, column=0, padx=8, pady=(0,3), sticky="ew")
        hdr.grid_columnconfigure(1, weight=1)
        hdr.grid_columnconfigure(2, weight=2)
        for col, txt in enumerate(["Thời gian","Văn bản gốc (Trung)","Văn bản dịch tiếng Việt"]):
            ctk.CTkLabel(hdr, text=txt, font=ctk.CTkFont(size=10, weight="bold"),
                         anchor="w").grid(row=0, column=col, padx=8, pady=5, sticky="ew")
        hdr.grid_columnconfigure(0, minsize=88)

        self._sub_scroll = ctk.CTkScrollableFrame(p, fg_color=("#ebebf5","#1a1a38"), height=260)
        self._sub_scroll.grid(row=2, column=0, sticky="ew", padx=8, pady=(0,8))
        self._sub_scroll.grid_columnconfigure(0, minsize=88)
        self._sub_scroll.grid_columnconfigure(1, weight=1)
        self._sub_scroll.grid_columnconfigure(2, weight=2)

        self._sub_placeholder = ctk.CTkLabel(
            self._sub_scroll,
            text="⬆️  Bấm '🚀 BẮT ĐẦU TOÀN BỘ' để bắt đầu",
            font=ctk.CTkFont(size=12), text_color="gray50")
        self._sub_placeholder.grid(row=0, column=0, columnspan=3, pady=40)

    def _build_subtitle_card(self, p, row):
        pass  # subtitle integrated in middle panel

    def _build_player_card(self, p, row):
        card = ctk.CTkFrame(p, fg_color="#0a0a0a", corner_radius=12)
        card.grid(row=row, column=0, padx=18, pady=(4,18), sticky="ew")
        card.grid_columnconfigure(0, weight=1)
        card.configure(height=420)
        card.grid_propagate(False)

        self._player = _VideoPreviewWidget(card)
        self._player.grid(row=0, column=0, sticky="nsew")
        card.grid_rowconfigure(0, weight=1)

    # ── Helpers ───────────────────────────────────────────────────────────

    def _ui(self, fn): self.after(0, fn)

    def _tset(self, tid, state, detail=""):
        self._ui(lambda: self._task_rows[tid].set_state(state, detail))

    def _thint(self, tid, text, color="#4da6ff"):
        self._ui(lambda: self._task_rows[tid].set_hint(text, color))

    def _auto_url(self):
        raw = self._url_entry.get()
        if not raw.strip():
            self._url_lbl.configure(text="")
            return
        ex = VideoDownloader.extract_url(raw)
        if not ex:
            self._url_lbl.configure(text="")
            return
        if raw.strip() != ex:
            self._url_entry.delete(0, "end")
            self._url_entry.insert(0, ex)
            self._url_lbl.configure(text="✅ URL trích xuất", text_color="#4CAF50")
        else:
            self._url_lbl.configure(text="")
        det = VideoDownloader.detect_platform(ex)
        for lbl, val in PLATFORMS.items():
            if val == det:
                self._plat_var.set(lbl)
                break

    def _pick_file(self):
        path = filedialog.askopenfilename(
            title="Chọn file video",
            filetypes=[("Video","*.mp4 *.avi *.mkv *.mov *.webm *.m4v *.flv *.ts"),
                       ("All","*.*")])
        if path:
            self._video_path = Path(path)
            self._url_entry.delete(0, "end")
            n = self._video_path.name
            self._file_lbl.configure(text=f"✅  {n[:72]}{'…' if len(n)>72 else ''}")

    def _on_voice(self, label):
        if label in FPT_VOICE_LABELS and not self.config.get("fpt_api_key","").strip():
            self._voice_warn.configure(text="⚠️  Giọng FPT cần API Key (⚙️ Cấu hình)")
        else:
            self._voice_warn.configure(text="")

    def _populate_table(self):
        for w in self._sub_scroll.winfo_children():
            w.destroy()
        self._trans_entries.clear()
        even = ("#eeeef8","#1e1e40")
        odd  = ("#e6e6f2","#1a1a38")
        for i, sub in enumerate(self._subtitles):
            bg = even if i % 2 == 0 else odd
            ctk.CTkLabel(self._sub_scroll, text=sub.time_display,
                         font=ctk.CTkFont(size=9, family="Courier"),
                         fg_color=bg, corner_radius=0, anchor="center").grid(
                row=i, column=0, padx=(2,1), pady=1, sticky="nsew")
            orig = sub.text if len(sub.text) <= 48 else sub.text[:45]+"…"
            ctk.CTkLabel(self._sub_scroll, text=orig, font=ctk.CTkFont(size=10),
                         fg_color=bg, corner_radius=0, anchor="w").grid(
                row=i, column=1, padx=(1,1), pady=1, sticky="nsew")
            e = ctk.CTkEntry(self._sub_scroll, font=ctk.CTkFont(size=10),
                              fg_color=bg, border_width=1,
                              border_color=("#c0c0e0","#3a3a6a"),
                              corner_radius=3, height=26)
            e.insert(0, sub.translated or "")
            e.grid(row=i, column=2, padx=(1,2), pady=1, sticky="ew")
            self._trans_entries.append(e)

    def _refresh_vi(self):
        for sub, e in zip(self._subtitles, self._trans_entries):
            e.delete(0, "end")
            e.insert(0, sub.translated or "")

    def _sync_vi(self):
        for sub, e in zip(self._subtitles, self._trans_entries):
            sub.translated = e.get()

    def _resume(self):
        self._sync_vi()
        self._continue_btn.grid_remove()
        self._resume_event.set()

    # ── Pipeline entry ────────────────────────────────────────────────────

    def _start_all(self):
        if self._busy: return
        url = self._url_entry.get().strip()
        if not url and not self._video_path:
            messagebox.showwarning("Thiếu thông tin", "Nhập link hoặc chọn file video.")
            return
        vl = self._voice_var.get()
        fk = self.config.get("fpt_api_key","").strip()
        if vl in FPT_VOICE_LABELS and not fk:
            messagebox.showwarning("Thiếu FPT Key", "Giọng FPT cần API Key.\nVào ⚙️ Cấu hình.")
            return

        self._busy = True
        self._start_btn.configure(state="disabled")
        for row in self._task_rows.values():
            row.set_state("pending")

        plat = PLATFORMS.get(self._plat_var.get(), "auto")
        ov = self._ov_slider.get() / 100.0
        dv = self._dv_slider.get() / 100.0

        threading.Thread(target=self._pipeline,
                         args=(url, plat, vl, fk, ov, dv,
                               self._burn_var.get(), self._pause_var.get()),
                         daemon=True).start()

    # ── Pipeline worker ───────────────────────────────────────────────────

    def _pipeline(self, url, plat, voice_label, fpt_key,
                  orig_vol, dub_vol, burn_sub, pause_after_translate):
        tts_files = []
        n = 0
        has_vi = False
        try:
            # ── TASK 1: Scan ─────────────────────────────────────────────
            self._tset("scan", "running")
            out_root = self.config.get_output_dir()
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            work_dir = out_root / f"project_{stamp}"
            work_dir.mkdir(parents=True, exist_ok=True)
            self._work_dir = work_dir

            if url:
                self._thint("scan", "🔄 Đang tải video...")
                dl = VideoDownloader(work_dir)
                self._video_path = dl.download(
                    url, platform=plat,
                    progress_callback=lambda m: self._thint("scan", m))

            if not self._video_path or not self._video_path.exists():
                raise RuntimeError("Không tìm thấy file video nguồn.")

            tr = AudioTranscriber(model_size=self.config.get("whisper_model","small"))
            audio = work_dir / "audio.wav"
            tr.extract_audio(self._video_path, audio,
                             lambda m: self._thint("scan", m))
            self._thint("scan", "🔍 Nhận dạng tiếng Trung...")
            self._subtitles = tr.transcribe(audio,
                                             progress_callback=lambda m: self._thint("scan", m))
            if not self._subtitles:
                raise RuntimeError("Không nhận dạng được giọng nói trong video.")
            n = len(self._subtitles)
            self._tset("scan", "done", f"Tìm thấy {n} đoạn thoại")
            self._ui(self._populate_table)

            # ── TASK 2: Translate ─────────────────────────────────────────
            api_key = self.config.get("openai_api_key","").strip()
            if not api_key:
                self._tset("translate", "skip", "Bỏ qua — chưa có OpenAI API Key")
            else:
                self._tset("translate", "running")
                trans = SubtitleTranslator(api_key)
                self._subtitles = trans.translate_batch(
                    self._subtitles,
                    progress_callback=lambda m: self._thint("translate", m))
                # Log bản dịch đầu tiên để debug
                if self._subtitles:
                    print(f"[Pipeline] Mẫu dịch: '{self._subtitles[0].text}' → '{self._subtitles[0].translated}'")
                self._tset("translate", "done", f"Đã dịch {n} câu")
                self._ui(self._refresh_vi)

            if pause_after_translate:
                self._ui(lambda: self._continue_btn.grid(
                    row=6, column=0, padx=10, pady=4, sticky="ew"))
                self._resume_event.clear()
                self._resume_event.wait()
                # Sau khi user nhấn Tiếp tục, đọc lại translations từ entries
                # (đã được _resume gọi _sync_vi)

            # ── TASK 3: TTS ───────────────────────────────────────────────
            self._tset("tts", "running")

            # Kiểm tra bản dịch trực tiếp từ sub.translated (không cần sync UI)
            # Bản dịch được set bởi translate_batch, độc lập với entry widgets
            def _is_vietnamese(text: str) -> bool:
                """True nếu text chứa ký tự Latin (tiếng Việt), không phải hoàn toàn CJK."""
                if not text or not text.strip():
                    return False
                cjk = sum(1 for c in text if '一' <= c <= '鿿')
                return cjk < len(text.strip()) * 0.5

            vi_subs = [s for s in self._subtitles if _is_vietnamese(s.translated or "")]
            has_vi = len(vi_subs) > 0
            print(f"[Pipeline] {len(vi_subs)}/{n} câu có bản dịch tiếng Việt")

            if not has_vi:
                self._tset("tts", "skip", "Bỏ qua — bản dịch trống hoặc vẫn là chữ Trung")
            else:
                tts_dir = work_dir / "tts"
                tts_dir.mkdir(exist_ok=True)
                eng = create_engine(voice_label, fpt_api_key=fpt_key)
                tts_files = eng.generate_all(
                    self._subtitles, tts_dir,
                    progress_callback=lambda m: self._thint("tts", m))
                ok = sum(1 for f in tts_files if f and f.exists())
                print(f"[Pipeline] TTS OK: {ok}/{n} clips")
                if ok == 0:
                    raise RuntimeError(
                        "TTS thất bại toàn bộ — lỗi kết nối Microsoft Edge TTS.\n\n"
                        "Thử lại sau vài giây. Nếu vẫn lỗi:\n"
                        "• Kiểm tra kết nối internet\n"
                        "• Thử chuyển sang giọng FPT.AI (⚙️ Cấu hình → nhập FPT Key)"
                    )
                self._tset("tts", "done", f"Tổng hợp OK {ok}/{n} đoạn")

            # ── TASK 4: Render ────────────────────────────────────────────
            self._tset("render", "running")
            ff = FFmpegProcessor()
            vid_dur = ff.get_duration(self._video_path)

            if has_vi and tts_files:
                dub = ff.build_dub_track(
                    self._subtitles, tts_files, vid_dur, work_dir,
                    progress_callback=lambda m: self._thint("render", m))
            else:
                dub = work_dir / "silence.wav"
                ff.make_silence(vid_dur + 1, dub)

            srt = None
            if burn_sub and self._subtitles and has_vi:
                srt = FFmpegProcessor.save_srt_safe(self._subtitles, work_dir)

            out_name = f"dubbed_{self._video_path.stem}_{stamp}.mp4"
            out_path = self.config.get_output_dir() / out_name
            ff.render_final(
                self._video_path, dub, out_path,
                original_volume=orig_vol, dub_volume=dub_vol,
                subtitle_path=srt,
                progress_callback=lambda m: self._thint("render", m))

            self._output_path = out_path
            self._tset("render", "done", f"→ {out_path.name}")
            self.config.add_history({
                "timestamp": datetime.now().isoformat(),
                "source": str(self._video_path),
                "output": str(out_path),
                "subtitle_count": n,
            })
            self._ui(lambda p=out_path: self._done(p))

        except Exception as exc:
            traceback.print_exc()
            msg = str(exc)
            for tid, row in self._task_rows.items():
                if row._state == "running":
                    row.set_state("error", msg[:80])
            self._ui(lambda m=msg: self._fail(m))

    def _done(self, out: Path):
        self._busy = False
        self._start_btn.configure(state="normal")
        self._player.load_and_play(out)
        # scroll to player
        self._sc._parent_canvas.yview_moveto(1.0)

    def _fail(self, msg: str):
        self._busy = False
        self._start_btn.configure(state="normal")
        messagebox.showerror("Lỗi xử lý", msg)
