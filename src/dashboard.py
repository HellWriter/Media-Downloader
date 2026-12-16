#!/usr/bin/env python3
"""
Media Downloader: CustomTkinter Dashboard (Windows 7 Light Style)
-----------------------------------------------------------------
A desktop GUI (built on customtkinter, which sits on top of Tkinter) for
downloading video/audio via yt-dlp, styled after a classic Windows 7 desktop
application.

Run with:
    python src/dashboard.py
or:
    python -m src.dashboard
"""

from __future__ import annotations

import queue
import sys
import tkinter as tk
import tkinter.filedialog as filedialog
import tkinter.messagebox as messagebox

try:
    import customtkinter as ctk
except ImportError:
    print("ERROR: customtkinter is not installed. Run: pip install customtkinter")
    sys.exit(1)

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

try:
    require_yt_dlp()
except ImportError as exc:
    print(f"ERROR: {exc}")
    sys.exit(1)

DEFAULT_OUTPUT_DIR = get_app_base_dir() / "downloads"

WIN7_BG = "#F0F0F0"
WIN7_HEADER_BG = "#FFFFFF"
WIN7_BORDER = "#CCCCCC"
WIN7_SEP = "#DFDFDF"
WIN7_HEADING = "#003399"
WIN7_TEXT = "#000000"
WIN7_SUBTEXT = "#444444"
WIN7_INPUT_BG = "#FFFFFF"
WIN7_INPUT_BORDER = "#ABADB3"
WIN7_BTN_BG = "#E1E1E1"
WIN7_BTN_HOVER = "#E5F1FB"
WIN7_BTN_BORDER = "#ADADAD"
WIN7_BTN_PRIMARY_BORDER = "#0078D7"
WIN7_PROGRESS_GREEN = "#06B025"
WIN7_PROGRESS_TRACK = "#E6E6E6"
WIN7_PROGRESS_BORDER = "#BCBCBC"
WIN7_STATUS_NORMAL = "#333333"
WIN7_STATUS_OK = "#006600"
WIN7_STATUS_ERR = "#B00020"


# ==========================================================================
# GUI
# ==========================================================================

ctk.set_appearance_mode("light")
ctk.set_default_color_theme("blue")


class DownloaderApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("Media Downloader")
        self.geometry("660x650")
        self.minsize(620, 610)
        self.configure(fg_color=WIN7_BG)

        self.worker: DownloadWorker | None = None
        self.msg_queue: queue.Queue = queue.Queue()

        self._build_layout()
        if not check_ffmpeg_available():
            self._log(
                "⚠ FFmpeg not detected on PATH or next to the app. "
                "Merging/converting media requires ffmpeg.exe."
            )
        self._poll_queue()

    # ---------------------------------------------------------------- UI --

    def _entry_kwargs(self) -> dict:
        return {
            "fg_color": WIN7_INPUT_BG,
            "border_color": WIN7_INPUT_BORDER,
            "border_width": 1,
            "text_color": WIN7_TEXT,
            "corner_radius": 2,
        }

    def _button_kwargs(self, primary: bool = False) -> dict:
        return {
            "fg_color": WIN7_BTN_BG,
            "hover_color": WIN7_BTN_HOVER,
            "border_color": WIN7_BTN_PRIMARY_BORDER if primary else WIN7_BTN_BORDER,
            "border_width": 1,
            "text_color": WIN7_TEXT,
            "text_color_disabled": "#777777",
            "corner_radius": 2,
        }

    def _option_menu_kwargs(self) -> dict:
        return {
            "fg_color": WIN7_BTN_BG,
            "button_color": "#D4D4D4",
            "button_hover_color": WIN7_BTN_HOVER,
            "dropdown_fg_color": WIN7_INPUT_BG,
            "dropdown_hover_color": WIN7_BTN_HOVER,
            "dropdown_text_color": WIN7_TEXT,
            "text_color": WIN7_TEXT,
            "text_color_disabled": "#777777",
            "corner_radius": 2,
        }

    def _group_frame(self, parent, title: str) -> ctk.CTkFrame:
        box = ctk.CTkFrame(
            parent,
            fg_color=WIN7_BG,
            border_width=1,
            border_color=WIN7_BORDER,
            corner_radius=2,
        )
        box.pack(fill="x", pady=(0, 10))
        ctk.CTkLabel(
            box,
            text=title,
            text_color=WIN7_HEADING,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
        ).pack(anchor="w", padx=12, pady=(8, 4))
        inner = ctk.CTkFrame(box, fg_color="transparent")
        inner.pack(fill="x", padx=12, pady=(0, 10))
        return inner

    def _build_layout(self):
        label_font = ctk.CTkFont(family="Segoe UI", size=12)

        # --- Top white header banner -------------------------------------
        header_banner = ctk.CTkFrame(self, fg_color=WIN7_HEADER_BG, corner_radius=0)
        header_banner.pack(fill="x")

        ctk.CTkLabel(
            header_banner,
            text="Media Downloader",
            text_color=WIN7_HEADING,
            font=ctk.CTkFont(family="Segoe UI", size=18, weight="bold"),
        ).pack(anchor="w", padx=16, pady=(12, 0))

        ctk.CTkLabel(
            header_banner,
            text="YouTube · Instagram · Facebook · X · TikTok · SoundCloud · more",
            text_color=WIN7_SUBTEXT,
            font=ctk.CTkFont(family="Segoe UI", size=12),
        ).pack(anchor="w", padx=16, pady=(2, 10))

        ctk.CTkFrame(self, height=1, fg_color=WIN7_SEP, corner_radius=0).pack(fill="x")

        # --- Main body ----------------------------------------------------
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=14, pady=12)

        # 1. Media Source
        url_inner = self._group_frame(body, "Media Source")
        ctk.CTkLabel(
            url_inner, text="Video / Audio URL:", text_color=WIN7_TEXT, font=label_font
        ).pack(anchor="w")
        self.url_entry = ctk.CTkEntry(
            url_inner,
            placeholder_text="https://www.youtube.com/watch?v=...",
            **self._entry_kwargs(),
        )
        self.url_entry.pack(fill="x", pady=(4, 0))

        # 2. Download Options
        options_inner = self._group_frame(body, "Download Options")
        options_inner.grid_columnconfigure((0, 1, 2), weight=1)

        mode_col = ctk.CTkFrame(options_inner, fg_color="transparent")
        mode_col.grid(row=0, column=0, sticky="ew", padx=(0, 10))
        ctk.CTkLabel(mode_col, text="Type:", text_color=WIN7_TEXT, font=label_font).pack(anchor="w")
        self.mode_var = ctk.StringVar(value="video")
        self.mode_menu = ctk.CTkSegmentedButton(
            mode_col,
            values=["video", "audio"],
            variable=self.mode_var,
            command=self._on_mode_change,
            fg_color="#DCDCDC",
            selected_color="#0078D7",
            selected_hover_color="#005A9E",
            unselected_color=WIN7_BTN_BG,
            unselected_hover_color=WIN7_BTN_HOVER,
            text_color=WIN7_TEXT,
            corner_radius=2,
        )
        self.mode_menu.pack(fill="x", pady=(4, 0))

        fmt_col = ctk.CTkFrame(options_inner, fg_color="transparent")
        fmt_col.grid(row=0, column=1, sticky="ew", padx=10)
        ctk.CTkLabel(fmt_col, text="Format:", text_color=WIN7_TEXT, font=label_font).pack(anchor="w")
        self.container_var = ctk.StringVar(value="mp4")
        self.container_menu = ctk.CTkOptionMenu(
            fmt_col,
            values=VIDEO_CONTAINERS,
            variable=self.container_var,
            command=self._on_container_change,
            **self._option_menu_kwargs(),
        )
        self.container_menu.pack(fill="x", pady=(4, 0))

        quality_col = ctk.CTkFrame(options_inner, fg_color="transparent")
        quality_col.grid(row=0, column=2, sticky="ew", padx=(10, 0))
        ctk.CTkLabel(quality_col, text="Quality:", text_color=WIN7_TEXT, font=label_font).pack(anchor="w")
        self.quality_var = ctk.StringVar(value="Best")
        self.quality_menu = ctk.CTkOptionMenu(
            quality_col,
            values=list(VIDEO_QUALITY_MAP.keys()),
            variable=self.quality_var,
            **self._option_menu_kwargs(),
        )
        self.quality_menu.pack(fill="x", pady=(4, 0))

        # 3. Destination & Authentication
        dest_inner = self._group_frame(body, "Destination & Authentication")
        ctk.CTkLabel(
            dest_inner, text="Output Directory:", text_color=WIN7_TEXT, font=label_font
        ).pack(anchor="w")

        out_row = ctk.CTkFrame(dest_inner, fg_color="transparent")
        out_row.pack(fill="x", pady=(4, 8))
        self.output_entry = ctk.CTkEntry(out_row, **self._entry_kwargs())
        self.output_entry.insert(0, str(DEFAULT_OUTPUT_DIR))
        self.output_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.browse_btn = ctk.CTkButton(
            out_row, text="Browse...", width=90, command=self._browse_output_dir, **self._button_kwargs()
        )
        self.browse_btn.pack(side="right")

        ctk.CTkLabel(
            dest_inner,
            text="Cookies (optional — for Instagram / Facebook / X):",
            text_color=WIN7_TEXT,
            font=label_font,
        ).pack(anchor="w")

        cookie_row = ctk.CTkFrame(dest_inner, fg_color="transparent")
        cookie_row.pack(fill="x", pady=(4, 0))
        self.cookie_source_var = ctk.StringVar(value="None")
        self.cookie_menu = ctk.CTkOptionMenu(
            cookie_row,
            values=COOKIE_UI_OPTIONS,
            variable=self.cookie_source_var,
            width=150,
            command=self._on_cookie_source_change,
            **self._option_menu_kwargs(),
        )
        self.cookie_menu.pack(side="left", padx=(0, 8))
        self.cookie_file_entry = ctk.CTkEntry(
            cookie_row,
            placeholder_text="Path to Netscape cookies.txt",
            **self._entry_kwargs(),
        )
        self.cookie_file_entry.configure(state="disabled")
        self.cookie_file_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.cookie_browse_btn = ctk.CTkButton(
            cookie_row,
            text="Browse...",
            width=90,
            command=self._browse_cookie_file,
            state="disabled",
            **self._button_kwargs(),
        )
        self.cookie_browse_btn.pack(side="right")

        # 4. Progress & Log
        log_box_frame = ctk.CTkFrame(
            body,
            fg_color=WIN7_BG,
            border_width=1,
            border_color=WIN7_BORDER,
            corner_radius=2,
        )
        log_box_frame.pack(fill="both", expand=True, pady=(0, 10))
        ctk.CTkLabel(
            log_box_frame,
            text="Progress & Activity Log",
            text_color=WIN7_HEADING,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
        ).pack(anchor="w", padx=12, pady=(8, 4))

        self.progress_bar = ctk.CTkProgressBar(
            log_box_frame,
            progress_color=WIN7_PROGRESS_GREEN,
            fg_color=WIN7_PROGRESS_TRACK,
            border_width=1,
            border_color=WIN7_PROGRESS_BORDER,
            corner_radius=2,
            height=16,
        )
        self.progress_bar.set(0)
        self.progress_bar.pack(fill="x", padx=12, pady=(2, 4))

        self.status_label = ctk.CTkLabel(
            log_box_frame,
            text="Idle",
            text_color=WIN7_STATUS_NORMAL,
            font=label_font,
            anchor="w",
        )
        self.status_label.pack(fill="x", padx=12, pady=(0, 4))

        self.log_box = ctk.CTkTextbox(
            log_box_frame,
            height=115,
            fg_color=WIN7_INPUT_BG,
            border_color=WIN7_INPUT_BORDER,
            border_width=1,
            text_color="#111111",
            corner_radius=2,
            font=ctk.CTkFont(family="Consolas", size=11),
        )
        self.log_box.pack(fill="both", expand=True, padx=12, pady=(0, 10))
        self.log_box.configure(state="disabled")

        # --- Bottom action bar -------------------------------------------
        ctk.CTkFrame(self, height=1, fg_color=WIN7_SEP, corner_radius=0).pack(fill="x")
        action_bar = ctk.CTkFrame(self, fg_color="transparent")
        action_bar.pack(fill="x", padx=14, pady=10)

        self.cancel_btn = ctk.CTkButton(
            action_bar,
            text="Cancel",
            width=110,
            height=30,
            command=self._cancel_download,
            state="disabled",
            **self._button_kwargs(),
        )
        self.cancel_btn.pack(side="right", padx=(8, 0))

        self.download_btn = ctk.CTkButton(
            action_bar,
            text="Download",
            width=130,
            height=30,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=self._start_download,
            **self._button_kwargs(primary=True),
        )
        self.download_btn.pack(side="right")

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
        chosen = filedialog.askdirectory(initialdir=self.output_entry.get() or str(DEFAULT_OUTPUT_DIR))
        if chosen:
            self.output_entry.delete(0, tk.END)
            self.output_entry.insert(0, chosen)

    def _on_cookie_source_change(self, _selected: str | None = None):
        self._update_cookie_controls()

    def _update_cookie_controls(self):
        use_file = self.cookie_source_var.get() == "cookies.txt file"
        state = "normal" if use_file else "disabled"
        self.cookie_file_entry.configure(state=state)
        self.cookie_browse_btn.configure(state=state)

    def _browse_cookie_file(self):
        chosen = filedialog.askopenfilename(
            title="Select cookies.txt",
            filetypes=[("Cookies files", "*.txt *.cookies"), ("All files", "*.*")],
        )
        if chosen:
            self.cookie_file_entry.configure(state="normal")
            self.cookie_file_entry.delete(0, tk.END)
            self.cookie_file_entry.insert(0, chosen)
            self._update_cookie_controls()

    def _resolve_cookie_settings(self) -> tuple[str | None, str | None]:
        choice = self.cookie_source_var.get()
        if choice == "None":
            return None, None
        if choice == "cookies.txt file":
            return None, self.cookie_file_entry.get().strip() or None
        return choice.lower(), None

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
        self.cookie_menu.configure(state="disabled" if running else "normal")
        if running:
            self.quality_menu.configure(state="disabled")
            self.cookie_file_entry.configure(state="disabled")
            self.cookie_browse_btn.configure(state="disabled")
        else:
            self._update_quality_state()
            self._update_cookie_controls()

    # --------------------------------------------------------- controller --

    def _start_download(self):
        url = self.url_entry.get().strip()
        output_dir = self.output_entry.get().strip() or str(DEFAULT_OUTPUT_DIR)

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

        self.progress_bar.set(0)
        self.status_label.configure(text="Starting...", text_color=WIN7_STATUS_NORMAL)
        self._log(f"→ Starting download: {sanitize_url_for_log(url)}")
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
            self.status_label.configure(text="Cancelling...", text_color=WIN7_STATUS_NORMAL)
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
                text_color=WIN7_STATUS_NORMAL,
            )

        elif mtype == "status":
            self.status_label.configure(text=msg.get("msg", ""), text_color=WIN7_STATUS_NORMAL)
            self._log(f"  {msg.get('msg', '')}")

        elif mtype == "done":
            success = msg.get("success", False)
            text = msg.get("msg", "")
            self._set_running_state(False)

            if success:
                self.progress_bar.set(1.0)
                self.status_label.configure(text=f"Done: {text}", text_color=WIN7_STATUS_OK)
                self._log(f"✔ {text}")
            else:
                self.progress_bar.set(0)
                self.status_label.configure(text=f"Failed: {text}", text_color=WIN7_STATUS_ERR)
                self._log(f"✖ {text}")


# ==========================================================================
# ENTRY POINT
# ==========================================================================

def main():
    app = DownloaderApp()
    app.mainloop()


if __name__ == "__main__":
    main()
