#!/usr/bin/env python3
"""
Media Downloader: CustomTkinter Dashboard
--------------------------------------------
A desktop GUI (built on customtkinter, which sits on top of Tkinter) for
downloading video/audio via yt-dlp, with format/quality selection, an
output-directory picker, and a live progress bar + status log.

Run with:
    python dashboard.py
"""

from __future__ import annotations

import queue
import sys
import tkinter as tk
import tkinter.filedialog as filedialog
import tkinter.messagebox as messagebox
from pathlib import Path

try:
    import customtkinter as ctk
except ImportError:
    print("ERROR: customtkinter is not installed. Run: pip install customtkinter")
    sys.exit(1)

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

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")


class DownloaderApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("Media Downloader")
        self.geometry("640x560")
        self.minsize(600, 520)

        self.worker: DownloadWorker | None = None
        self.msg_queue: queue.Queue = queue.Queue()

        self._build_layout()
        if not check_ffmpeg_available():
            self._log(
                "⚠ FFmpeg not detected on PATH. Merging/converting media requires FFmpeg."
            )
        self._poll_queue()

    # ---------------------------------------------------------------- UI --

    def _build_layout(self):
        pad = {"padx": 20, "pady": 8}

        # --- Header -----------------------------------------------------
        header = ctk.CTkLabel(
            self, text="Media Downloader",
            font=ctk.CTkFont(size=22, weight="bold")
        )
        header.pack(anchor="w", padx=20, pady=(20, 0))

        subtitle = ctk.CTkLabel(
            self, text="YouTube · Vimeo · TikTok · SoundCloud · more",
            text_color="gray60"
        )
        subtitle.pack(anchor="w", padx=20, pady=(0, 10))

        # --- URL input ----------------------------------------------------
        url_frame = ctk.CTkFrame(self, fg_color="transparent")
        url_frame.pack(fill="x", **pad)
        ctk.CTkLabel(url_frame, text="Video / Audio URL").pack(anchor="w")
        self.url_entry = ctk.CTkEntry(
            url_frame, placeholder_text="https://www.youtube.com/watch?v=..."
        )
        self.url_entry.pack(fill="x", pady=(4, 0))

        # --- Mode / format / quality row ----------------------------------
        options_frame = ctk.CTkFrame(self, fg_color="transparent")
        options_frame.pack(fill="x", **pad)
        options_frame.grid_columnconfigure((0, 1, 2), weight=1)

        # Mode
        mode_col = ctk.CTkFrame(options_frame, fg_color="transparent")
        mode_col.grid(row=0, column=0, sticky="ew", padx=(0, 10))
        ctk.CTkLabel(mode_col, text="Type").pack(anchor="w")
        self.mode_var = ctk.StringVar(value="video")
        self.mode_menu = ctk.CTkSegmentedButton(
            mode_col, values=["video", "audio"], variable=self.mode_var,
            command=self._on_mode_change
        )
        self.mode_menu.pack(fill="x", pady=(4, 0))

        # Container / format
        fmt_col = ctk.CTkFrame(options_frame, fg_color="transparent")
        fmt_col.grid(row=0, column=1, sticky="ew", padx=10)
        ctk.CTkLabel(fmt_col, text="Format").pack(anchor="w")
        self.container_var = ctk.StringVar(value="mp4")
        self.container_menu = ctk.CTkOptionMenu(
            fmt_col,
            values=VIDEO_CONTAINERS,
            variable=self.container_var,
            command=self._on_container_change,
        )
        self.container_menu.pack(fill="x", pady=(4, 0))

        # Quality
        quality_col = ctk.CTkFrame(options_frame, fg_color="transparent")
        quality_col.grid(row=0, column=2, sticky="ew", padx=(10, 0))
        ctk.CTkLabel(quality_col, text="Quality").pack(anchor="w")
        self.quality_var = ctk.StringVar(value="Best")
        self.quality_menu = ctk.CTkOptionMenu(
            quality_col, values=list(VIDEO_QUALITY_MAP.keys()),
            variable=self.quality_var
        )
        self.quality_menu.pack(fill="x", pady=(4, 0))

        # --- Output directory ----------------------------------------------
        out_frame = ctk.CTkFrame(self, fg_color="transparent")
        out_frame.pack(fill="x", **pad)
        ctk.CTkLabel(out_frame, text="Output Directory").pack(anchor="w")

        out_row = ctk.CTkFrame(out_frame, fg_color="transparent")
        out_row.pack(fill="x", pady=(4, 0))
        self.output_entry = ctk.CTkEntry(out_row)
        self.output_entry.insert(0, str(Path("./downloads").resolve()))
        self.output_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.browse_btn = ctk.CTkButton(
            out_row, text="Browse...", width=90, command=self._browse_output_dir
        )
        self.browse_btn.pack(side="right")

        # --- Download button -------------------------------------------
        self.download_btn = ctk.CTkButton(
            self, text="Download", height=40,
            font=ctk.CTkFont(size=14, weight="bold"),
            command=self._start_download
        )
        self.download_btn.pack(fill="x", padx=20, pady=(14, 6))

        self.cancel_btn = ctk.CTkButton(
            self, text="Cancel", height=32, fg_color="#8c2f2f",
            hover_color="#6e2323", command=self._cancel_download, state="disabled"
        )
        self.cancel_btn.pack(fill="x", padx=20, pady=(0, 10))

        # --- Progress bar + status ---------------------------------------
        self.progress_bar = ctk.CTkProgressBar(self)
        self.progress_bar.set(0)
        self.progress_bar.pack(fill="x", padx=20, pady=(6, 4))

        self.status_label = ctk.CTkLabel(
            self, text="Idle", text_color="gray70", anchor="w"
        )
        self.status_label.pack(fill="x", padx=20)

        # --- Log box ------------------------------------------------------
        self.log_box = ctk.CTkTextbox(self, height=140)
        self.log_box.pack(fill="both", expand=True, padx=20, pady=(10, 20))
        self.log_box.configure(state="disabled")

    # ------------------------------------------------------------ events --

    def _on_mode_change(self, selected_mode: str):
        if selected_mode == "video":
            self.container_menu.configure(values=VIDEO_CONTAINERS)
            self.container_var.set(VIDEO_CONTAINERS[0])
            self.quality_menu.configure(values=list(VIDEO_QUALITY_MAP.keys()))
            self.quality_var.set("Best")
        else:
            self.container_menu.configure(values=AUDIO_CONTAINERS)
            self.container_var.set(AUDIO_CONTAINERS[0])
            self.quality_menu.configure(values=list(AUDIO_QUALITY_MAP.keys()))
            self.quality_var.set("320kbps")
        self._update_quality_state()

    def _on_container_change(self, _selected_container: str | None = None):
        self._update_quality_state()

    def _update_quality_state(self):
        if self.mode_var.get() == "audio" and self.container_var.get() == "wav":
            self.quality_menu.configure(state="disabled")
        else:
            self.quality_menu.configure(state="normal")

    def _browse_output_dir(self):
        chosen = filedialog.askdirectory(initialdir=self.output_entry.get() or ".")
        if chosen:
            self.output_entry.delete(0, tk.END)
            self.output_entry.insert(0, chosen)

    def _log(self, text: str):
        self.log_box.configure(state="normal")
        self.log_box.insert("end", text + "\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def _set_running_state(self, running: bool):
        self.download_btn.configure(
            state="disabled" if running else "normal",
            text="Downloading..." if running else "Download"
        )
        self.cancel_btn.configure(state="normal" if running else "disabled")
        self.url_entry.configure(state="disabled" if running else "normal")
        self.mode_menu.configure(state="disabled" if running else "normal")
        self.container_menu.configure(state="disabled" if running else "normal")
        self.output_entry.configure(state="disabled" if running else "normal")
        self.browse_btn.configure(state="disabled" if running else "normal")
        if running:
            self.quality_menu.configure(state="disabled")
        else:
            self._update_quality_state()

    # --------------------------------------------------------- controller --

    def _start_download(self):
        url = self.url_entry.get().strip()
        output_dir = self.output_entry.get().strip() or "./downloads"

        if not url:
            messagebox.showwarning("Missing URL", "Please enter a video or audio URL.")
            return
        if not is_valid_url(url):
            messagebox.showwarning("Invalid URL", "That doesn't look like a valid URL.")
            return

        self.progress_bar.set(0)
        self.status_label.configure(text="Starting...", text_color="gray70")
        self._log(f"→ Starting download: {sanitize_url_for_log(url)}")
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
            self.status_label.configure(text="Cancelling...", text_color="gray70")
            self._log("→ Cancel requested...")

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
            self.progress_bar.set(min(percent / 100.0, 1.0))
            self.status_label.configure(
                text=f"Downloading {msg.get('filename', '')}: "
                     f"{percent:.1f}% at {msg.get('speed', 'N/A')} "
                     f"(ETA {msg.get('eta', 'N/A')})",
                text_color="gray70",
            )

        elif mtype == "status":
            self.status_label.configure(text=msg.get("msg", ""), text_color="gray70")
            self._log(f"  {msg.get('msg', '')}")

        elif mtype == "done":
            success = msg.get("success", False)
            text = msg.get("msg", "")
            self._set_running_state(False)

            if success:
                self.progress_bar.set(1.0)
                self.status_label.configure(text=f"Done: {text}", text_color="#4caf50")
                self._log(f"✔ {text}")
            else:
                self.progress_bar.set(0)
                self.status_label.configure(text=f"Failed: {text}", text_color="#e05252")
                self._log(f"✖ {text}")


# ==========================================================================
# ENTRY POINT
# ==========================================================================

def main():
    app = DownloaderApp()
    app.mainloop()


if __name__ == "__main__":
    main()