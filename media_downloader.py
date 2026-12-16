"""
Media Downloader: Core Download Logic
-----------------------------------
Framework-agnostic download helpers and background worker thread powered by
yt-dlp. Imported by both ``dashboard.py`` (CustomTkinter) and
``dashboard_tk.py`` (Tkinter/ttk).
"""

import os
import queue
import re
import threading
from pathlib import Path

try:
    import yt_dlp
except ImportError:
    yt_dlp = None

HAS_YT_DLP = yt_dlp is not None


def require_yt_dlp():
    """Return the yt_dlp module or raise a helpful ImportError if missing."""
    if yt_dlp is None:
        raise ImportError("yt-dlp is not installed. Run: pip install yt-dlp")
    return yt_dlp


URL_REGEX = re.compile(
    r'^(https?://)([\w\-]+\.)+[\w\-]+(/[\w\-./?%&=+#]*)?$', re.IGNORECASE
)

VIDEO_QUALITY_MAP = {
    "Best": "bestvideo+bestaudio/best",
    "1080p": "bestvideo[height<=1080]+bestaudio/best[height<=1080]",
    "720p": "bestvideo[height<=720]+bestaudio/best[height<=720]",
    "480p": "bestvideo[height<=480]+bestaudio/best[height<=480]",
}

AUDIO_QUALITY_MAP = {
    "320kbps": "320",
    "256kbps": "256",
    "192kbps": "192",
    "128kbps": "128",
}

VIDEO_CONTAINERS = ["mp4", "mkv"]
AUDIO_CONTAINERS = ["mp3", "wav"]


def is_valid_url(url: str) -> bool:
    """Return True if *url* matches a basic HTTP/HTTPS URL format."""
    return bool(URL_REGEX.match(url.strip()))


def build_ydl_opts(mode: str, container: str, quality: str,
                   output_dir: str, progress_hook) -> dict:
    """Build yt-dlp configuration dictionary for the requested download."""
    out_template = os.path.join(output_dir, "%(title)s.%(ext)s")
    opts = {
        "outtmpl": out_template,
        "progress_hooks": [progress_hook],
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "retries": 5,
        "fragment_retries": 5,
        "socket_timeout": 30,
    }
    if mode == "video":
        opts["format"] = VIDEO_QUALITY_MAP.get(quality, VIDEO_QUALITY_MAP["Best"])
        opts["merge_output_format"] = container
    else:
        opts["format"] = "bestaudio/best"
        opts["postprocessors"] = [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": container,
            "preferredquality": AUDIO_QUALITY_MAP.get(quality, "320"),
        }]
    return opts


class DownloadWorker(threading.Thread):
    """
    Runs the actual yt-dlp download on a background thread so the GUI never
    freezes. Communicates back to the main thread exclusively through a
    thread-safe queue: the GUI polls this queue via `after()`.
    """

    def __init__(self, url: str, mode: str, container: str, quality: str,
                 output_dir: str, msg_queue: "queue.Queue"):
        super().__init__(daemon=True)
        self.url = url
        self.mode = mode
        self.container = container
        self.quality = quality
        self.output_dir = output_dir
        self.queue = msg_queue
        self._cancelled = threading.Event()

    def cancel(self):
        self._cancelled.set()

    def _hook(self, d: dict):
        if self._cancelled.is_set():
            raise yt_dlp.utils.DownloadError("Cancelled by user")

        status = d.get("status")
        if status == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            downloaded = d.get("downloaded_bytes", 0)
            percent = (downloaded / total * 100) if total else 0.0
            self.queue.put({
                "type": "progress",
                "percent": percent,
                "speed": d.get("_speed_str", "N/A").strip(),
                "eta": d.get("_eta_str", "N/A").strip(),
                "filename": os.path.basename(d.get("filename", "")),
            })
        elif status == "finished":
            self.queue.put({"type": "status", "msg": "Converting / finalizing..."})

    def run(self):
        # 1. Validate
        if not is_valid_url(self.url):
            self.queue.put({"type": "done", "success": False,
                            "msg": "Invalid URL format."})
            return

        if yt_dlp is None:
            self.queue.put({"type": "done", "success": False,
                            "msg": "yt-dlp is not installed. Run: pip install yt-dlp"})
            return

        out_path = Path(self.output_dir).expanduser().resolve()
        try:
            out_path.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            self.queue.put({"type": "done", "success": False,
                            "msg": f"Cannot create output folder: {e}"})
            return

        # 2. Probe URL first so we fail fast with a clean message
        self.queue.put({"type": "status", "msg": "Resolving URL..."})
        try:
            with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True,
                                   "skip_download": True}) as ydl:
                info = ydl.extract_info(self.url, download=False)
                title = info.get("title", "media") if info else "media"
        except yt_dlp.utils.DownloadError as e:
            self.queue.put({"type": "done", "success": False,
                            "msg": f"Could not resolve URL: {e}"})
            return
        except Exception as e:
            self.queue.put({"type": "done", "success": False,
                            "msg": f"Unexpected error: {e}"})
            return

        self.queue.put({"type": "status", "msg": f"Found: {title}"})

        # 3. Download
        try:
            opts = build_ydl_opts(self.mode, self.container, self.quality,
                                  str(out_path), self._hook)
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.download([self.url])
        except yt_dlp.utils.DownloadError as e:
            msg = str(e)
            if "Cancelled by user" in msg:
                self.queue.put({"type": "done", "success": False, "msg": "Cancelled."})
            elif "Private video" in msg or "sign in" in msg.lower():
                self.queue.put({"type": "done", "success": False,
                                "msg": "Content is private or restricted."})
            elif "Unsupported URL" in msg:
                self.queue.put({"type": "done", "success": False,
                                "msg": "This URL/site is not supported."})
            else:
                self.queue.put({"type": "done", "success": False,
                                "msg": f"Download failed: {msg}"})
            return
        except Exception as e:
            self.queue.put({"type": "done", "success": False,
                            "msg": f"Unexpected error: {e}"})
            return

        self.queue.put({"type": "done", "success": True,
                        "msg": f"Saved to {out_path}"})
