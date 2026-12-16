#!/usr/bin/env python3
"""
Media Downloader: Tkinter Dashboard (no external GUI dependencies)
----------------------------------------------------------------------
A desktop GUI built entirely on Python's built-in tkinter/ttk: no
customtkinter required. Only third-party dependency is yt-dlp.

Run with:
    python dashboard_tk.py
"""

from __future__ import annotations

import queue
import sys
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path

from media_downloader import (
    AUDIO_CONTAINERS,
    AUDIO_QUALITY_MAP,
    VIDEO_CONTAINERS,
    VIDEO_QUALITY_MAP,
    DownloadWorker,
    check_ffmpeg_available,
    is_valid_url,
    require_yt_dlp,
    sanitize_url_for_log,
)

try:
    require_yt_dlp()
except ImportError as exc:
    print(f"ERROR: {exc}")
    sys.exit(1)


# ==========================================================================
# GUI
# ==========================================================================

BG = "#1e1e1e"
PANEL = "#262626"
ACCENT = "#3b82f6"
ACCENT_HOVER = "#2563eb"
TEXT = "#e5e5e5"
SUBTEXT = "#9ca3af"
SUCCESS = "#4caf50"
ERROR = "#e05252"
DANGER = "#8c2f2f"
DANGER_HOVER = "#6e2323"


class DownloaderApp(tk.Tk):
    def __init__(self):
        super().__init__()

        self.title("Media Downloader")
        self.geometry("640x580")
        self.minsize(600, 540)
        self.configure(bg=BG)

        self.worker: DownloadWorker | None = None
        self.msg_queue: queue.Queue = queue.Queue()

        self._setup_style()
        self._build_layout()
        if not check_ffmpeg_available():
            self._log(
                "[WARN] FFmpeg not detected on PATH. Merging/converting media requires FFmpeg."
            )
        self._poll_queue()

    # ---------------------------------------------------------------- UI --

    def _setup_style(self):
        style = ttk.Style(self)
        style.theme_use("clam")

        style.configure("TFrame", background=BG)
        style.configure("Panel.TFrame", background=BG)

        style.configure("TLabel", background=BG, foreground=TEXT, font=("Segoe UI", 10))
        style.configure("Header.TLabel", background=BG, foreground=TEXT,
                         font=("Segoe UI", 18, "bold"))
        style.configure("Sub.TLabel", background=BG, foreground=SUBTEXT, font=("Segoe UI", 10))
        style.configure("Status.TLabel", background=BG, foreground=SUBTEXT, font=("Segoe UI", 10))

        style.configure("TEntry", fieldbackground=PANEL, foreground=TEXT,
                         insertcolor=TEXT, borderwidth=0, padding=8)
        style.map("TEntry", fieldbackground=[("readonly", PANEL)])

        style.configure("TMenubutton", background=PANEL, foreground=TEXT,
                         borderwidth=0, padding=8, font=("Segoe UI", 10))
        style.map("TMenubutton", background=[("active", PANEL)])

        style.configure("TRadiobutton", background=BG, foreground=TEXT,
                         font=("Segoe UI", 10))
        style.map("TRadiobutton", background=[("active", BG)])

        style.configure("Accent.TButton", background=ACCENT, foreground="white",
                         borderwidth=0, padding=10, font=("Segoe UI", 11, "bold"))
        style.map("Accent.TButton",
                  background=[("active", ACCENT_HOVER), ("disabled", "#3a3a3a")],
                  foreground=[("disabled", "#777777")])

        style.configure("Danger.TButton", background=DANGER, foreground="white",
                         borderwidth=0, padding=8, font=("Segoe UI", 10))
        style.map("Danger.TButton",
                  background=[("active", DANGER_HOVER), ("disabled", "#3a3a3a")],
                  foreground=[("disabled", "#777777")])

        style.configure("Secondary.TButton", background=PANEL, foreground=TEXT,
                         borderwidth=0, padding=8, font=("Segoe UI", 10))
        style.map("Secondary.TButton", background=[("active", "#333333")])

        style.configure("TProgressbar", troughcolor=PANEL, background=ACCENT,
                         borderwidth=0, thickness=14)

    def _build_layout(self):
        pad_x = 20

        # --- Header ---
        header = ttk.Label(self, text="Media Downloader", style="Header.TLabel")
        header.pack(anchor="w", padx=pad_x, pady=(20, 0))

        subtitle = ttk.Label(self, text="YouTube · Vimeo · TikTok · SoundCloud · more",
                              style="Sub.TLabel")
        subtitle.pack(anchor="w", padx=pad_x, pady=(0, 14))

        # --- URL input ---
        url_frame = ttk.Frame(self, style="Panel.TFrame")
        url_frame.pack(fill="x", padx=pad_x, pady=6)
        ttk.Label(url_frame, text="Video / Audio URL").pack(anchor="w")
        self.url_var = tk.StringVar()
        self.url_entry = ttk.Entry(url_frame, textvariable=self.url_var)
        self.url_entry.pack(fill="x", pady=(4, 0), ipady=4)

        # --- Mode / format / quality row ---
        options_frame = ttk.Frame(self, style="Panel.TFrame")
        options_frame.pack(fill="x", padx=pad_x, pady=10)
        options_frame.grid_columnconfigure((0, 1, 2), weight=1)

        # Mode (radio buttons)
        mode_col = ttk.Frame(options_frame, style="Panel.TFrame")
        mode_col.grid(row=0, column=0, sticky="ew", padx=(0, 10))
        ttk.Label(mode_col, text="Type").pack(anchor="w")
        self.mode_var = tk.StringVar(value="video")
        mode_radio_frame = ttk.Frame(mode_col, style="Panel.TFrame")
        mode_radio_frame.pack(anchor="w", pady=(4, 0))
        self.video_radio = ttk.Radiobutton(
            mode_radio_frame,
            text="Video",
            value="video",
            variable=self.mode_var,
            command=self._on_mode_change,
        )
        self.video_radio.pack(side="left", padx=(0, 10))
        self.audio_radio = ttk.Radiobutton(
            mode_radio_frame,
            text="Audio",
            value="audio",
            variable=self.mode_var,
            command=self._on_mode_change,
        )
        self.audio_radio.pack(side="left")

        # Container / format
        fmt_col = ttk.Frame(options_frame, style="Panel.TFrame")
        fmt_col.grid(row=0, column=1, sticky="ew", padx=10)
        ttk.Label(fmt_col, text="Format").pack(anchor="w")
        self.container_var = tk.StringVar(value="mp4")
        self.container_menu = ttk.OptionMenu(
            fmt_col,
            self.container_var,
            VIDEO_CONTAINERS[0],
            *VIDEO_CONTAINERS,
            command=self._on_container_change,
        )
        self.container_menu.pack(fill="x", pady=(4, 0))

        # Quality
        quality_col = ttk.Frame(options_frame, style="Panel.TFrame")
        quality_col.grid(row=0, column=2, sticky="ew", padx=(10, 0))
        ttk.Label(quality_col, text="Quality").pack(anchor="w")
        self.quality_var = tk.StringVar(value="Best")
        quality_keys = list(VIDEO_QUALITY_MAP.keys())
        self.quality_menu = ttk.OptionMenu(
            quality_col, self.quality_var, quality_keys[0], *quality_keys
        )
        self.quality_menu.pack(fill="x", pady=(4, 0))

        # --- Output directory ---
        out_frame = ttk.Frame(self, style="Panel.TFrame")
        out_frame.pack(fill="x", padx=pad_x, pady=6)
        ttk.Label(out_frame, text="Output Directory").pack(anchor="w")

        out_row = ttk.Frame(out_frame, style="Panel.TFrame")
        out_row.pack(fill="x", pady=(4, 0))
        self.output_var = tk.StringVar(value=str(Path("./downloads").resolve()))
        self.output_entry = ttk.Entry(out_row, textvariable=self.output_var)
        self.output_entry.pack(side="left", fill="x", expand=True, padx=(0, 8), ipady=4)
        self.browse_btn = ttk.Button(
            out_row,
            text="Browse...",
            style="Secondary.TButton",
            command=self._browse_output_dir,
        )
        self.browse_btn.pack(side="right")

        # --- Download / Cancel buttons ---
        self.download_btn = ttk.Button(
            self, text="Download", style="Accent.TButton", command=self._start_download
        )
        self.download_btn.pack(fill="x", padx=pad_x, pady=(14, 6))

        self.cancel_btn = ttk.Button(
            self, text="Cancel", style="Danger.TButton",
            command=self._cancel_download, state="disabled"
        )
        self.cancel_btn.pack(fill="x", padx=pad_x, pady=(0, 10))

        # --- Progress bar + status ---
        self.progress_var = tk.DoubleVar(value=0)
        self.progress_bar = ttk.Progressbar(
            self, style="TProgressbar", variable=self.progress_var,
            maximum=100, mode="determinate"
        )
        self.progress_bar.pack(fill="x", padx=pad_x, pady=(6, 4))

        self.status_label = ttk.Label(self, text="Idle", style="Status.TLabel", anchor="w")
        self.status_label.pack(fill="x", padx=pad_x)

        # --- Log box ---
        log_frame = ttk.Frame(self, style="Panel.TFrame")
        log_frame.pack(fill="both", expand=True, padx=pad_x, pady=(10, 20))

        self.log_box = tk.Text(
            log_frame, height=8, bg=PANEL, fg=TEXT, insertbackground=TEXT,
            relief="flat", wrap="word", font=("Consolas", 9)
        )
        self.log_box.pack(side="left", fill="both", expand=True)
        self.log_box.configure(state="disabled")

        log_scroll = ttk.Scrollbar(log_frame, command=self.log_box.yview)
        log_scroll.pack(side="right", fill="y")
        self.log_box.configure(yscrollcommand=log_scroll.set)

    # ------------------------------------------------------------ events --

    def _on_mode_change(self):
        mode = self.mode_var.get()
        menu = self.container_menu["menu"]
        menu.delete(0, "end")

        if mode == "video":
            for c in VIDEO_CONTAINERS:
                menu.add_command(
                    label=c,
                    command=lambda v=c: self._select_container(v),
                )
            self.container_var.set(VIDEO_CONTAINERS[0])

            qmenu = self.quality_menu["menu"]
            qmenu.delete(0, "end")
            for q in VIDEO_QUALITY_MAP.keys():
                qmenu.add_command(label=q, command=lambda v=q: self.quality_var.set(v))
            self.quality_var.set("Best")
        else:
            for c in AUDIO_CONTAINERS:
                menu.add_command(
                    label=c,
                    command=lambda v=c: self._select_container(v),
                )
            self.container_var.set(AUDIO_CONTAINERS[0])

            qmenu = self.quality_menu["menu"]
            qmenu.delete(0, "end")
            for q in AUDIO_QUALITY_MAP.keys():
                qmenu.add_command(label=q, command=lambda v=q: self.quality_var.set(v))
            self.quality_var.set("320kbps")
        self._update_quality_state()

    def _select_container(self, value: str):
        self.container_var.set(value)
        self._update_quality_state()

    def _on_container_change(self, _selected: str | None = None):
        self._update_quality_state()

    def _update_quality_state(self):
        if self.mode_var.get() == "audio" and self.container_var.get() == "wav":
            self.quality_menu.configure(state="disabled")
        else:
            self.quality_menu.configure(state="normal")

    def _browse_output_dir(self):
        chosen = filedialog.askdirectory(initialdir=self.output_var.get() or ".")
        if chosen:
            self.output_var.set(chosen)

    def _log(self, text: str):
        self.log_box.configure(state="normal")
        self.log_box.insert("end", text + "\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def _set_running_state(self, running: bool):
        state = "disabled" if running else "normal"
        self.download_btn.configure(
            state=state,
            text="Downloading..." if running else "Download"
        )
        self.cancel_btn.configure(state="normal" if running else "disabled")
        self.url_entry.configure(state=state)
        self.video_radio.configure(state=state)
        self.audio_radio.configure(state=state)
        self.container_menu.configure(state=state)
        self.output_entry.configure(state=state)
        self.browse_btn.configure(state=state)
        if running:
            self.quality_menu.configure(state="disabled")
        else:
            self._update_quality_state()

    # --------------------------------------------------------- controller --

    def _start_download(self):
        url = self.url_var.get().strip()
        output_dir = self.output_var.get().strip() or "./downloads"

        if not url:
            messagebox.showwarning("Missing URL", "Please enter a video or audio URL.")
            return
        if not is_valid_url(url):
            messagebox.showwarning("Invalid URL", "That doesn't look like a valid URL.")
            return

        self.progress_var.set(0)
        self.status_label.configure(text="Starting...", foreground=SUBTEXT)
        self._log(f"-> Starting download: {sanitize_url_for_log(url)}")
        self._set_running_state(True)

        self.worker = DownloadWorker(
            url=url,
            mode=self.mode_var.get(),
            container=self.container_var.get(),
            quality=self.quality_var.get(),
            output_dir=output_dir,
            msg_queue=self.msg_queue,
        )
        self.worker.start()

    def _cancel_download(self):
        if self.worker and self.worker.is_alive():
            self.worker.cancel()
            self.status_label.configure(text="Cancelling...")
            self._log("-> Cancel requested...")

    def _poll_queue(self):
        try:
            while True:
                msg = self.msg_queue.get_nowait()
                self._handle_message(msg)
        except queue.Empty:
            pass
        self.after(120, self._poll_queue)

    def _handle_message(self, msg: dict):
        mtype = msg.get("type")

        if mtype == "progress":
            percent = msg.get("percent", 0.0)
            self.progress_var.set(min(percent, 100.0))
            self.status_label.configure(
                text=f"Downloading {msg.get('filename', '')} - "
                     f"{percent:.1f}% at {msg.get('speed', 'N/A')} "
                     f"(ETA {msg.get('eta', 'N/A')})",
                foreground=SUBTEXT,
            )

        elif mtype == "status":
            self.status_label.configure(text=msg.get("msg", ""), foreground=SUBTEXT)
            self._log(f"  {msg.get('msg', '')}")

        elif mtype == "done":
            success = msg.get("success", False)
            text = msg.get("msg", "")
            self._set_running_state(False)

            if success:
                self.progress_var.set(100)
                self.status_label.configure(text=f"Done - {text}", foreground=SUCCESS)
                self._log(f"[OK] {text}")
            else:
                self.progress_var.set(0)
                self.status_label.configure(text=f"Failed - {text}", foreground=ERROR)
                self._log(f"[FAIL] {text}")


# ==========================================================================
# ENTRY POINT
# ==========================================================================

def main():
    app = DownloaderApp()
    app.mainloop()


if __name__ == "__main__":
    main()