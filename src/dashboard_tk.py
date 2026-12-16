#!/usr/bin/env python3
"""
Media Downloader: Traditional Windows 7 Desktop GUI (Tkinter / ttk)
-------------------------------------------------------------------
A portable, zero-external-GUI-dependency desktop application using native
Windows 7 / Vista ttk styling. Only third-party dependency is yt-dlp.

Run with:
    python src/dashboard_tk.py
or:
    python -m src.dashboard_tk
"""

from __future__ import annotations

import ctypes
import os
import queue
import sys
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

try:
    from src.media_downloader import (
        AUDIO_CONTAINERS,
        AUDIO_QUALITY_MAP,
        COOKIE_UI_OPTIONS,
        VIDEO_CONTAINERS,
        VIDEO_QUALITY_MAP,
        DownloadWorker,
        check_ffmpeg_available,
        get_app_base_dir,
        is_valid_url,
        require_yt_dlp,
        sanitize_url_for_log,
    )
except ImportError:
    from media_downloader import (
        AUDIO_CONTAINERS,
        AUDIO_QUALITY_MAP,
        COOKIE_UI_OPTIONS,
        VIDEO_CONTAINERS,
        VIDEO_QUALITY_MAP,
        DownloadWorker,
        check_ffmpeg_available,
        get_app_base_dir,
        is_valid_url,
        require_yt_dlp,
        sanitize_url_for_log,
    )


def _enable_windows_dpi_awareness() -> None:
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _ensure_yt_dlp_available() -> None:
    try:
        require_yt_dlp()
    except ImportError as exc:
        try:
            root = tk.Tk()
            root.withdraw()
            messagebox.showerror("Missing Dependency", str(exc))
            root.destroy()
        except Exception:
            print(f"ERROR: {exc}")
        sys.exit(1)


DEFAULT_OUTPUT_DIR = get_app_base_dir() / "downloads"

# Classic Windows 7 light palette
WIN7_BG = "#F0F0F0"
WIN7_HEADER_BG = "#FFFFFF"
WIN7_BORDER = "#DFDFDF"
WIN7_HEADING = "#003399"
WIN7_TEXT = "#000000"
WIN7_SUBTEXT = "#444444"
WIN7_STATUS_NORMAL = "#333333"
WIN7_STATUS_OK = "#006600"
WIN7_STATUS_ERR = "#B00020"
WIN7_LOG_BG = "#FFFFFF"
WIN7_LOG_FG = "#111111"


class DownloaderApp(tk.Tk):
    def __init__(self):
        super().__init__()

        self.title("Media Downloader")
        self.geometry("660x620")
        self.minsize(620, 580)
        self.configure(bg=WIN7_BG)

        self.worker: DownloadWorker | None = None
        self.msg_queue: queue.Queue = queue.Queue()

        self._setup_style()
        self._build_menu()
        self._build_layout()

        if not check_ffmpeg_available():
            self._log(
                "[WARN] FFmpeg not detected on PATH or next to the app. "
                "Merging/converting media requires ffmpeg.exe."
            )
        self._poll_queue()

    # ---------------------------------------------------------------- UI --

    def _setup_style(self):
        style = ttk.Style(self)
        available = style.theme_names()
        for preferred in ("vista", "xpnative", "winnative", "clam"):
            if preferred in available:
                style.theme_use(preferred)
                break

        style.configure("TFrame", background=WIN7_BG)
        style.configure("Header.TFrame", background=WIN7_HEADER_BG)
        style.configure("TLabel", background=WIN7_BG, foreground=WIN7_TEXT, font=("Segoe UI", 9))
        style.configure(
            "HeaderTitle.TLabel",
            background=WIN7_HEADER_BG,
            foreground=WIN7_HEADING,
            font=("Segoe UI", 13),
        )
        style.configure(
            "HeaderSub.TLabel",
            background=WIN7_HEADER_BG,
            foreground=WIN7_SUBTEXT,
            font=("Segoe UI", 9),
        )
        style.configure("TLabelframe", background=WIN7_BG)
        style.configure(
            "TLabelframe.Label",
            background=WIN7_BG,
            foreground=WIN7_HEADING,
            font=("Segoe UI", 9),
        )
        style.configure("TRadiobutton", background=WIN7_BG, foreground=WIN7_TEXT, font=("Segoe UI", 9))
        style.configure("Status.TLabel", background=WIN7_BG, foreground=WIN7_STATUS_NORMAL, font=("Segoe UI", 9))
        style.configure("Bar.TLabel", background=WIN7_BG, foreground=WIN7_SUBTEXT, font=("Segoe UI", 8))

    def _build_menu(self):
        menubar = tk.Menu(self)

        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="Select Output Folder...", command=self._browse_output_dir)
        file_menu.add_command(label="Open Downloads Folder", command=self._open_downloads_folder)
        file_menu.add_separator()
        file_menu.add_command(label="Exit", command=self.destroy)
        menubar.add_cascade(label="File", menu=file_menu)

        edit_menu = tk.Menu(menubar, tearoff=0)
        edit_menu.add_command(label="Paste URL", command=self._paste_url)
        edit_menu.add_command(label="Clear Log", command=self._clear_log)
        menubar.add_cascade(label="Edit", menu=edit_menu)

        help_menu = tk.Menu(menubar, tearoff=0)
        help_menu.add_command(label="About Media Downloader", command=self._show_about)
        menubar.add_cascade(label="Help", menu=help_menu)

        self.configure(menu=menubar)

    def _build_layout(self):
        # --- Top white header banner ---
        header_frame = ttk.Frame(self, style="Header.TFrame")
        header_frame.pack(fill="x")

        header_inner = ttk.Frame(header_frame, style="Header.TFrame")
        header_inner.pack(fill="x", padx=16, pady=(10, 10))
        ttk.Label(header_inner, text="Media Downloader", style="HeaderTitle.TLabel").pack(anchor="w")
        ttk.Label(
            header_inner,
            text="Download video or audio from YouTube, Instagram, Facebook, X, TikTok, and more.",
            style="HeaderSub.TLabel",
        ).pack(anchor="w", pady=(2, 0))

        tk.Frame(self, height=1, bg=WIN7_BORDER).pack(fill="x")

        # --- Main body ---
        body = ttk.Frame(self)
        body.pack(fill="both", expand=True, padx=12, pady=(10, 8))

        # 1. Media Source group
        source_group = ttk.LabelFrame(body, text="Media Source", padding=(10, 8))
        source_group.pack(fill="x", pady=(0, 8))
        source_group.columnconfigure(1, weight=1)

        ttk.Label(source_group, text="URL:").grid(row=0, column=0, sticky="w", padx=(0, 8))
        self.url_var = tk.StringVar()
        self.url_entry = ttk.Entry(source_group, textvariable=self.url_var)
        self.url_entry.grid(row=0, column=1, sticky="ew", padx=(0, 6))
        self.paste_btn = ttk.Button(source_group, text="Paste", width=9, command=self._paste_url)
        self.paste_btn.grid(row=0, column=2, sticky="e")

        # 2. Download Options group
        options_group = ttk.LabelFrame(body, text="Download Options", padding=(10, 8))
        options_group.pack(fill="x", pady=(0, 8))
        options_group.columnconfigure((0, 1, 2), weight=1)

        type_col = ttk.Frame(options_group)
        type_col.grid(row=0, column=0, sticky="ew", padx=(0, 10))
        ttk.Label(type_col, text="Type:").pack(anchor="w")
        self.mode_var = tk.StringVar(value="video")
        radio_row = ttk.Frame(type_col)
        radio_row.pack(anchor="w", pady=(4, 0))
        self.video_radio = ttk.Radiobutton(
            radio_row,
            text="Video",
            value="video",
            variable=self.mode_var,
            command=self._on_mode_change,
        )
        self.video_radio.pack(side="left", padx=(0, 12))
        self.audio_radio = ttk.Radiobutton(
            radio_row,
            text="Audio",
            value="audio",
            variable=self.mode_var,
            command=self._on_mode_change,
        )
        self.audio_radio.pack(side="left")

        fmt_col = ttk.Frame(options_group)
        fmt_col.grid(row=0, column=1, sticky="ew", padx=10)
        ttk.Label(fmt_col, text="Format:").pack(anchor="w")
        self.container_var = tk.StringVar(value=VIDEO_CONTAINERS[0])
        self.container_menu = ttk.Combobox(
            fmt_col,
            textvariable=self.container_var,
            values=VIDEO_CONTAINERS,
            state="readonly",
        )
        self.container_menu.bind("<<ComboboxSelected>>", self._on_container_change)
        self.container_menu.pack(fill="x", pady=(4, 0))

        qual_col = ttk.Frame(options_group)
        qual_col.grid(row=0, column=2, sticky="ew", padx=(10, 0))
        ttk.Label(qual_col, text="Quality:").pack(anchor="w")
        quality_keys = list(VIDEO_QUALITY_MAP.keys())
        self.quality_var = tk.StringVar(value=quality_keys[0])
        self.quality_menu = ttk.Combobox(
            qual_col,
            textvariable=self.quality_var,
            values=quality_keys,
            state="readonly",
        )
        self.quality_menu.pack(fill="x", pady=(4, 0))

        # 3. Destination & Authentication group
        dest_group = ttk.LabelFrame(body, text="Destination & Authentication", padding=(10, 8))
        dest_group.pack(fill="x", pady=(0, 8))
        dest_group.columnconfigure(1, weight=1)

        ttk.Label(dest_group, text="Save to:").grid(row=0, column=0, sticky="w", padx=(0, 8), pady=(0, 6))
        self.output_var = tk.StringVar(value=str(DEFAULT_OUTPUT_DIR))
        self.output_entry = ttk.Entry(dest_group, textvariable=self.output_var)
        self.output_entry.grid(row=0, column=1, columnspan=2, sticky="ew", padx=(0, 6), pady=(0, 6))
        self.browse_btn = ttk.Button(dest_group, text="Browse...", width=10, command=self._browse_output_dir)
        self.browse_btn.grid(row=0, column=3, sticky="e", pady=(0, 6))

        ttk.Label(dest_group, text="Cookies:").grid(row=1, column=0, sticky="w", padx=(0, 8))
        self.cookie_source_var = tk.StringVar(value="None")
        self.cookie_menu = ttk.Combobox(
            dest_group,
            textvariable=self.cookie_source_var,
            values=COOKIE_UI_OPTIONS,
            state="readonly",
            width=15,
        )
        self.cookie_menu.bind("<<ComboboxSelected>>", self._on_cookie_source_change)
        self.cookie_menu.grid(row=1, column=1, sticky="w", padx=(0, 6))

        self.cookie_file_var = tk.StringVar()
        self.cookie_file_entry = ttk.Entry(dest_group, textvariable=self.cookie_file_var, state="disabled")
        self.cookie_file_entry.grid(row=1, column=2, sticky="ew", padx=(0, 6))
        dest_group.columnconfigure(1, weight=0)
        dest_group.columnconfigure(2, weight=1)

        self.cookie_browse_btn = ttk.Button(
            dest_group,
            text="Browse...",
            width=10,
            command=self._browse_cookie_file,
            state="disabled",
        )
        self.cookie_browse_btn.grid(row=1, column=3, sticky="e")

        # 4. Progress & Activity Log group
        log_group = ttk.LabelFrame(body, text="Progress & Activity Log", padding=(10, 8))
        log_group.pack(fill="both", expand=True)

        self.progress_var = tk.DoubleVar(value=0)
        self.progress_bar = ttk.Progressbar(
            log_group,
            variable=self.progress_var,
            maximum=100,
            mode="determinate",
        )
        self.progress_bar.pack(fill="x", pady=(0, 6))

        self.status_label = ttk.Label(log_group, text="Idle", style="Status.TLabel", anchor="w")
        self.status_label.pack(fill="x", pady=(0, 6))

        log_frame = ttk.Frame(log_group)
        log_frame.pack(fill="both", expand=True)

        self.log_box = tk.Text(
            log_frame,
            height=8,
            bg=WIN7_LOG_BG,
            fg=WIN7_LOG_FG,
            insertbackground=WIN7_LOG_FG,
            relief="sunken",
            borderwidth=1,
            wrap="word",
            font=("Consolas", 9),
        )
        self.log_box.pack(side="left", fill="both", expand=True)
        self.log_box.configure(state="disabled")

        log_scroll = ttk.Scrollbar(log_frame, orient="vertical", command=self.log_box.yview)
        log_scroll.pack(side="right", fill="y")
        self.log_box.configure(yscrollcommand=log_scroll.set)

        # --- Bottom action bar ---
        tk.Frame(self, height=1, bg=WIN7_BORDER).pack(fill="x")
        action_bar = ttk.Frame(self)
        action_bar.pack(fill="x", padx=12, pady=8)

        self.clear_log_btn = ttk.Button(action_bar, text="Clear Log", width=11, command=self._clear_log)
        self.clear_log_btn.pack(side="left")

        self.cancel_btn = ttk.Button(
            action_bar,
            text="Cancel",
            width=12,
            command=self._cancel_download,
            state="disabled",
        )
        self.cancel_btn.pack(side="right", padx=(6, 0))

        self.download_btn = ttk.Button(
            action_bar,
            text="Download",
            width=14,
            command=self._start_download,
            default="active",
        )
        self.download_btn.pack(side="right")

        # --- Classic sunken Windows 7 status bar ---
        status_bar = tk.Frame(self, bg=WIN7_BG, relief="sunken", borderwidth=1)
        status_bar.pack(fill="x", side="bottom")

        self.bar_state_label = ttk.Label(status_bar, text="Ready", style="Bar.TLabel", anchor="w")
        self.bar_state_label.pack(side="left", padx=6, pady=2)

        ffmpeg_text = (
            "FFmpeg: Ready"
            if check_ffmpeg_available()
            else "FFmpeg: Not found (place ffmpeg.exe next to app)"
        )
        self.bar_ffmpeg_label = ttk.Label(status_bar, text=ffmpeg_text, style="Bar.TLabel", anchor="e")
        self.bar_ffmpeg_label.pack(side="right", padx=6, pady=2)

    # ------------------------------------------------------------ events --

    def _on_mode_change(self):
        mode = self.mode_var.get()
        if mode == "video":
            self.container_menu.configure(values=VIDEO_CONTAINERS)
            self.container_var.set(VIDEO_CONTAINERS[0])
            q_keys = list(VIDEO_QUALITY_MAP.keys())
            self.quality_menu.configure(values=q_keys)
            self.quality_var.set("Best")
        else:
            self.container_menu.configure(values=AUDIO_CONTAINERS)
            self.container_var.set(AUDIO_CONTAINERS[0])
            q_keys = list(AUDIO_QUALITY_MAP.keys())
            self.quality_menu.configure(values=q_keys)
            self.quality_var.set("320kbps")
        self._update_quality_state()

    def _on_container_change(self, _event=None):
        self._update_quality_state()

    def _update_quality_state(self):
        if self.mode_var.get() == "audio" and self.container_var.get() == "wav":
            self.quality_menu.configure(state="disabled")
        else:
            self.quality_menu.configure(state="readonly")

    def _on_cookie_source_change(self, _event=None):
        self._update_cookie_controls()

    def _update_cookie_controls(self):
        use_file = self.cookie_source_var.get() == "cookies.txt file"
        state = "normal" if use_file else "disabled"
        self.cookie_file_entry.configure(state=state)
        self.cookie_browse_btn.configure(state=state)

    def _browse_output_dir(self):
        chosen = filedialog.askdirectory(initialdir=self.output_var.get() or str(DEFAULT_OUTPUT_DIR))
        if chosen:
            self.output_var.set(chosen)

    def _browse_cookie_file(self):
        chosen = filedialog.askopenfilename(
            title="Select cookies.txt",
            filetypes=[("Cookies files", "*.txt *.cookies"), ("All files", "*.*")],
        )
        if chosen:
            self.cookie_file_var.set(chosen)

    def _paste_url(self):
        try:
            text = self.clipboard_get().strip()
        except tk.TclError:
            return
        if text:
            self.url_var.set(text)

    def _open_downloads_folder(self):
        target = Path(self.output_var.get().strip() or DEFAULT_OUTPUT_DIR).expanduser().resolve()
        try:
            target.mkdir(parents=True, exist_ok=True)
            if sys.platform == "win32":
                os.startfile(str(target))
            else:
                webbrowser.open(target.as_uri())
        except Exception as exc:
            messagebox.showerror("Open Folder Failed", f"Could not open folder:\n{exc}")

    def _show_about(self):
        try:
            yt_ver = require_yt_dlp().version.__version__
        except Exception:
            yt_ver = "unknown"
        messagebox.showinfo(
            "About Media Downloader",
            f"Media Downloader (Portable Windows 7 Edition)\n"
            f"Engine: yt-dlp {yt_ver}\n\n"
            f"Supports YouTube, Instagram, Facebook, X/Twitter, TikTok, and more.",
        )

    def _clear_log(self):
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.configure(state="disabled")

    def _resolve_cookie_settings(self) -> tuple[str | None, str | None]:
        choice = self.cookie_source_var.get()
        if choice == "None":
            return None, None
        if choice == "cookies.txt file":
            return None, self.cookie_file_var.get().strip() or None
        return choice.lower(), None

    def _log(self, text: str):
        self.log_box.configure(state="normal")
        self.log_box.insert("end", text + "\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def _set_running_state(self, running: bool):
        entry_state = "disabled" if running else "normal"
        combo_state = "disabled" if running else "readonly"

        self.download_btn.configure(
            state=entry_state,
            text="Downloading..." if running else "Download",
        )
        self.cancel_btn.configure(state="normal" if running else "disabled")
        self.url_entry.configure(state=entry_state)
        self.paste_btn.configure(state=entry_state)
        self.video_radio.configure(state=entry_state)
        self.audio_radio.configure(state=entry_state)
        self.container_menu.configure(state=combo_state)
        self.output_entry.configure(state=entry_state)
        self.browse_btn.configure(state=entry_state)
        self.cookie_menu.configure(state=combo_state)
        if running:
            self.quality_menu.configure(state="disabled")
            self.cookie_file_entry.configure(state="disabled")
            self.cookie_browse_btn.configure(state="disabled")
        else:
            self._update_quality_state()
            self._update_cookie_controls()

    # --------------------------------------------------------- controller --

    def _start_download(self):
        url = self.url_var.get().strip()
        output_dir = self.output_var.get().strip() or str(DEFAULT_OUTPUT_DIR)

        if not url:
            messagebox.showwarning("Missing URL", "Please enter a video or audio URL.")
            return
        if not is_valid_url(url):
            messagebox.showwarning("Invalid URL", "That doesn't look like a valid URL.")
            return

        cookies_browser, cookie_file = self._resolve_cookie_settings()
        if self.cookie_source_var.get() == "cookies.txt file" and not cookie_file:
            messagebox.showwarning(
                "Missing Cookies File",
                "Please select a cookies.txt file or set Cookies to None.",
            )
            return

        self.progress_var.set(0)
        self.status_label.configure(text="Starting...", foreground=WIN7_STATUS_NORMAL)
        self.bar_state_label.configure(text="Downloading...")
        self._log(f"-> Starting download: {sanitize_url_for_log(url)}")
        self._set_running_state(True)

        self.worker = DownloadWorker(
            url=url,
            mode=self.mode_var.get(),
            container=self.container_var.get(),
            quality=self.quality_var.get(),
            output_dir=output_dir,
            msg_queue=self.msg_queue,
            cookies_from_browser=cookies_browser,
            cookie_file=cookie_file,
        )
        self.worker.start()

    def _cancel_download(self):
        if self.worker and self.worker.is_alive():
            self.worker.cancel()
            self.status_label.configure(text="Cancelling...", foreground=WIN7_STATUS_NORMAL)
            self.bar_state_label.configure(text="Cancelling...")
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
                foreground=WIN7_STATUS_NORMAL,
            )

        elif mtype == "status":
            self.status_label.configure(text=msg.get("msg", ""), foreground=WIN7_STATUS_NORMAL)
            self._log(f"  {msg.get('msg', '')}")

        elif mtype == "done":
            success = msg.get("success", False)
            text = msg.get("msg", "")
            self._set_running_state(False)

            if success:
                self.progress_var.set(100)
                self.status_label.configure(text=f"Done - {text}", foreground=WIN7_STATUS_OK)
                self.bar_state_label.configure(text="Done")
                self._log(f"[OK] {text}")
            else:
                self.progress_bar.stop()
                self.progress_var.set(0)
                self.status_label.configure(text=f"Failed - {text}", foreground=WIN7_STATUS_ERR)
                self.bar_state_label.configure(text="Failed")
                self._log(f"[FAIL] {text}")


# ==========================================================================
# ENTRY POINT
# ==========================================================================

def main():
    _enable_windows_dpi_awareness()
    _ensure_yt_dlp_available()
    app = DownloaderApp()
    app.mainloop()


if __name__ == "__main__":
    main()
