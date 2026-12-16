"""
Media Downloader: Core Download Logic
-----------------------------------
Framework-agnostic download helpers and background worker thread powered by
yt-dlp. Imported by both ``dashboard.py`` (CustomTkinter) and
``dashboard_tk.py`` (Tkinter/ttk).
"""

from __future__ import annotations

import ipaddress
import os
import queue
import re
import shutil
import threading
from pathlib import Path
from urllib.parse import parse_qsl, quote_plus, urlencode, urlparse, urlunparse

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


ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
DOMAIN_LABEL_RE = re.compile(r"^[a-zA-Z0-9-]+$")

SENSITIVE_QUERY_KEYS = {
    "token",
    "access_token",
    "auth",
    "authorization",
    "key",
    "api_key",
    "apikey",
    "sig",
    "signature",
    "secret",
    "password",
    "passwd",
    "pwd",
    "session",
    "sessionid",
    "cookie",
    "cookies",
    "credential",
    "credentials",
    "jwt",
}

SENSITIVE_KEY_SUBSTRINGS = ("token", "secret", "key", "pass", "auth", "sig")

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


def strip_ansi(text: str) -> str:
    """Remove ANSI escape sequences from *text*."""
    return ANSI_ESCAPE_RE.sub("", text)


def check_ffmpeg_available() -> bool:
    """Return True if the ``ffmpeg`` executable is available on PATH."""
    return shutil.which("ffmpeg") is not None


def _is_blocked_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def is_valid_url(url: str) -> bool:
    """
    Validate that *url* is a public HTTP/HTTPS URL without embedded
    credentials, control characters, or local/private SSRF targets.
    """
    if not isinstance(url, str):
        return False

    cleaned = url.strip()
    if not cleaned:
        return False

    if any(ord(ch) <= 32 or ord(ch) == 127 for ch in cleaned):
        return False

    try:
        parsed = urlparse(cleaned)
        port = parsed.port
    except ValueError:
        return False

    if port is not None and not (1 <= port <= 65535):
        return False

    if parsed.scheme.lower() not in ("http", "https"):
        return False

    if parsed.username is not None or parsed.password is not None:
        return False

    host = parsed.hostname
    if not host:
        return False

    host_lower = host.lower()
    if (
        host_lower == "localhost"
        or host_lower.endswith(".local")
        or host_lower.endswith(".localhost")
    ):
        return False

    try:
        ip_obj = ipaddress.ip_address(host)
        return not _is_blocked_ip(ip_obj)
    except ValueError:
        pass

    if "[" in parsed.netloc or "]" in parsed.netloc:
        return False

    if "." not in host or host.startswith(".") or host.endswith("."):
        return False

    labels = host.split(".")
    for label in labels:
        if not label or len(label) > 63 or not DOMAIN_LABEL_RE.match(label):
            return False

    return True


def _is_sensitive_param(param_name: str) -> bool:
    lowered = param_name.lower()
    if lowered in SENSITIVE_QUERY_KEYS:
        return True
    return any(sub in lowered for sub in SENSITIVE_KEY_SUBSTRINGS)


def sanitize_url_for_log(url: str) -> str:
    """
    Return a privacy-safe representation of *url* for UI/log output by
    stripping embedded userinfo and redacting sensitive query parameters.
    """
    if not isinstance(url, str):
        return "[invalid-url]"

    cleaned = url.strip()
    if not cleaned:
        return "[invalid-url]"

    try:
        parsed = urlparse(cleaned)
        port = parsed.port
    except ValueError:
        return "[invalid-url]"

    host = parsed.hostname
    if not host:
        return "[invalid-url]"

    formatted_host = f"[{host}]" if ":" in host else host
    netloc = f"{formatted_host}:{port}" if port is not None else formatted_host

    if parsed.query:
        pairs = parse_qsl(parsed.query, keep_blank_values=True)
        sanitized_parts = []
        for k, v in pairs:
            if _is_sensitive_param(k):
                sanitized_parts.append(f"{quote_plus(k)}=[REDACTED]")
            else:
                sanitized_parts.append(urlencode([(k, v)]))
        sanitized_query = "&".join(sanitized_parts)
    else:
        sanitized_query = ""

    return urlunparse((
        parsed.scheme,
        netloc,
        parsed.path,
        parsed.params,
        sanitized_query,
        parsed.fragment,
    ))


def build_ydl_opts(mode: str, container: str, quality: str,
                   output_dir: str, progress_hook) -> dict:
    """Build hardened yt-dlp configuration dictionary for the requested download."""
    out_template = os.path.join(output_dir, "%(title).150s.%(ext)s")
    opts = {
        "outtmpl": out_template,
        "progress_hooks": [progress_hook],
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "no_color": True,
        "windowsfilenames": True,
        "nocheckcertificate": False,
        "retries": 5,
        "fragment_retries": 5,
        "socket_timeout": 30,
    }
    if mode == "video":
        opts["format"] = VIDEO_QUALITY_MAP.get(quality, VIDEO_QUALITY_MAP["Best"])
        opts["merge_output_format"] = container
    else:
        opts["format"] = "bestaudio/best"
        postprocessor = {
            "key": "FFmpegExtractAudio",
            "preferredcodec": container,
        }
        if container != "wav":
            postprocessor["preferredquality"] = AUDIO_QUALITY_MAP.get(quality, "320")
        opts["postprocessors"] = [postprocessor]
    return opts


class DownloadWorker(threading.Thread):
    """
    Runs the actual yt-dlp download on a background thread so the GUI never
    freezes. Communicates back to the main thread exclusively through a
    thread-safe queue: the GUI polls this queue via `after()`.
    """

    def __init__(self, url: str, mode: str, container: str, quality: str,
                 output_dir: str, msg_queue: queue.Queue):
        super().__init__(daemon=True)
        self.url = url
        self.mode = mode
        self.container = container
        self.quality = quality
        self.output_dir = output_dir
        self.queue = msg_queue
        self._cancelled = threading.Event()
        self._title_reported = False

    def cancel(self):
        self._cancelled.set()

    def _hook(self, d: dict):
        if self._cancelled.is_set():
            raise yt_dlp.utils.DownloadError("Cancelled by user")

        if not self._title_reported:
            title = (d.get("info_dict") or {}).get("title")
            if title:
                self._title_reported = True
                self.queue.put({
                    "type": "status",
                    "msg": f"Found: {strip_ansi(str(title))}",
                })

        status = d.get("status")
        if status == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            downloaded = d.get("downloaded_bytes", 0)
            percent = (downloaded / total * 100) if total else 0.0
            speed = strip_ansi(str(d.get("_speed_str") or "N/A")).strip()
            eta = strip_ansi(str(d.get("_eta_str") or "N/A")).strip()
            filename = strip_ansi(os.path.basename(d.get("filename") or ""))
            self.queue.put({
                "type": "progress",
                "percent": percent,
                "speed": speed,
                "eta": eta,
                "filename": filename,
            })
        elif status == "finished":
            self.queue.put({"type": "status", "msg": "Converting / finalizing..."})

    def run(self):
        # 1. Validate URL and dependencies
        if not is_valid_url(self.url):
            self.queue.put({
                "type": "done",
                "success": False,
                "msg": "Invalid URL format.",
            })
            return

        if yt_dlp is None:
            self.queue.put({
                "type": "done",
                "success": False,
                "msg": "yt-dlp is not installed. Run: pip install yt-dlp",
            })
            return

        if not isinstance(self.output_dir, str) or "\x00" in self.output_dir:
            self.queue.put({
                "type": "done",
                "success": False,
                "msg": "Invalid output directory path.",
            })
            return

        out_path = Path(self.output_dir).expanduser().resolve()
        if out_path.exists() and not out_path.is_dir():
            self.queue.put({
                "type": "done",
                "success": False,
                "msg": f"Output path is not a directory: {out_path}",
            })
            return

        try:
            out_path.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            self.queue.put({
                "type": "done",
                "success": False,
                "msg": f"Cannot create output folder: {e}",
            })
            return

        if not check_ffmpeg_available():
            self.queue.put({
                "type": "done",
                "success": False,
                "msg": "FFmpeg not found on system PATH. Please install FFmpeg to merge/convert media.",
            })
            return

        if self._cancelled.is_set():
            self.queue.put({"type": "done", "success": False, "msg": "Cancelled."})
            return

        # 2. Download directly (single request with noplaylist: True)
        self.queue.put({"type": "status", "msg": "Resolving URL..."})
        try:
            opts = build_ydl_opts(
                self.mode, self.container, self.quality, str(out_path), self._hook
            )
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.download([self.url])
        except yt_dlp.utils.DownloadError as e:
            msg = strip_ansi(str(e))
            if "Cancelled by user" in msg:
                self.queue.put({"type": "done", "success": False, "msg": "Cancelled."})
            elif "Private video" in msg or "sign in" in msg.lower():
                self.queue.put({
                    "type": "done",
                    "success": False,
                    "msg": "Content is private or restricted.",
                })
            elif "Unsupported URL" in msg:
                self.queue.put({
                    "type": "done",
                    "success": False,
                    "msg": "This URL/site is not supported.",
                })
            else:
                self.queue.put({
                    "type": "done",
                    "success": False,
                    "msg": f"Download failed: {msg}",
                })
            return
        except Exception as e:
            self.queue.put({
                "type": "done",
                "success": False,
                "msg": f"Unexpected error: {strip_ansi(str(e))}",
            })
            return

        self.queue.put({
            "type": "done",
            "success": True,
            "msg": f"Saved to {out_path}",
        })
