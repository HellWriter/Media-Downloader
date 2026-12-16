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
import sys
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
TIKTOK_MOBILE_VIDEO_RE = re.compile(r"^/v/(\d+)(?:\.html)?/?$")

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

INSTAGRAM_HOSTS = {
    "instagr.am",
    "www.instagr.am",
    "m.instagram.com",
    "instagram.com",
    "www.instagram.com",
}

TWITTER_WRAPPER_HOSTS = {
    "vxtwitter.com",
    "www.vxtwitter.com",
    "fxtwitter.com",
    "www.fxtwitter.com",
    "fixvx.com",
    "www.fixvx.com",
    "fixupx.com",
    "www.fixupx.com",
}

TWITTER_HOSTS = {
    "x.com",
    "www.x.com",
    "m.x.com",
    "mobile.x.com",
    "twitter.com",
    "www.twitter.com",
    "m.twitter.com",
    "mobile.twitter.com",
} | TWITTER_WRAPPER_HOSTS

FACEBOOK_HOSTS = {
    "m.facebook.com",
    "mbasic.facebook.com",
    "web.facebook.com",
    "facebook.com",
    "www.facebook.com",
}

TIKTOK_HOSTS = {
    "tiktok.com",
    "www.tiktok.com",
    "m.tiktok.com",
}

SUPPORTED_COOKIE_BROWSERS = (
    "chrome",
    "edge",
    "firefox",
    "brave",
    "opera",
    "chromium",
    "safari",
    "vivaldi",
)

COOKIE_UI_OPTIONS = [
    "None",
    "Chrome",
    "Edge",
    "Firefox",
    "Brave",
    "Opera",
    "cookies.txt file",
]

VIDEO_QUALITY_MAP = {
    "Best": "bestvideo+bestaudio/best",
    "1080p": "bestvideo[height<=1080]+bestaudio/best[height<=1080]/best",
    "720p": "bestvideo[height<=720]+bestaudio/best[height<=720]/best",
    "480p": "bestvideo[height<=480]+bestaudio/best[height<=480]/best",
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


def get_app_base_dir() -> Path:
    """Return the portable app directory (next to the .exe when frozen, else repo root)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def find_ffmpeg() -> str | None:
    """Locate ffmpeg in the PyInstaller bundle, portable app directory, or system PATH."""
    candidates: list[Path] = []

    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        bundle_dir = Path(meipass)
        candidates.extend([bundle_dir / "ffmpeg.exe", bundle_dir / "ffmpeg"])

    base_dir = get_app_base_dir()
    candidates.extend([
        base_dir / "ffmpeg.exe",
        base_dir / "ffmpeg" / "ffmpeg.exe",
        base_dir / "ffmpeg" / "bin" / "ffmpeg.exe",
        base_dir / "ffmpeg",
    ])

    for candidate in candidates:
        if candidate.is_file():
            return str(candidate.resolve())

    return shutil.which("ffmpeg")


def check_ffmpeg_available() -> bool:
    """Return True if an ``ffmpeg`` executable is available locally or on PATH."""
    return find_ffmpeg() is not None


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


def _strip_surrounding_wrappers(text: str) -> str:
    cleaned = text.strip()
    if len(cleaned) >= 2 and cleaned[0] == "<" and cleaned[-1] == ">":
        cleaned = cleaned[1:-1].strip()
    if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in ('"', "'"):
        cleaned = cleaned[1:-1].strip()
    return cleaned


def _filter_query(query: str, drop_keys: set[str]) -> str:
    if not query:
        return ""
    kept = [
        (k, v)
        for k, v in parse_qsl(query, keep_blank_values=True)
        if k.lower() not in drop_keys and not k.lower().startswith("utm_")
    ]
    return urlencode(kept) if kept else ""


def normalize_url(url: str) -> str:
    """
    Normalize known social media share/mobile/wrapper URLs and strip noisy
    tracking parameters so yt-dlp extractors match reliably, while leaving
    YouTube and other hosts untouched.
    """
    if not isinstance(url, str):
        return ""

    cleaned = _strip_surrounding_wrappers(url)
    if not cleaned:
        return cleaned

    try:
        parsed = urlparse(cleaned)
        port = parsed.port
    except ValueError:
        return cleaned

    host = parsed.hostname
    if not host:
        return cleaned

    host_lower = host.lower()
    new_path = parsed.path

    if host_lower in INSTAGRAM_HOSTS:
        new_host = "www.instagram.com"
        drop_keys = {"igsh", "igshid", "fbclid"}
    elif host_lower in TWITTER_HOSTS:
        new_host = "x.com"
        drop_keys = {"s", "t", "ref_src", "ref_url", "fbclid"}
    elif host_lower in FACEBOOK_HOSTS:
        new_host = "www.facebook.com"
        drop_keys = {"fbclid", "mibextid", "rdid", "share_url"}
    elif host_lower in TIKTOK_HOSTS:
        new_host = "www.tiktok.com"
        if host_lower == "m.tiktok.com":
            match = TIKTOK_MOBILE_VIDEO_RE.match(parsed.path)
            if match:
                new_path = f"/@_/video/{match.group(1)}"
        drop_keys = {"_t", "_r", "is_from_webapp", "sender_device", "fbclid"}
    else:
        return cleaned

    new_netloc = f"{new_host}:{port}" if port is not None else new_host
    new_query = _filter_query(parsed.query, drop_keys)

    return urlunparse((
        parsed.scheme,
        new_netloc,
        new_path,
        parsed.params,
        new_query,
        parsed.fragment,
    ))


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


def build_ydl_opts(
    mode: str,
    container: str,
    quality: str,
    output_dir: str,
    progress_hook,
    cookies_from_browser: str | None = None,
    cookie_file: str | None = None,
) -> dict:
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
        "extractor_retries": 3,
        "socket_timeout": 30,
        "geo_bypass": True,
        "concurrent_fragment_downloads": 4,
        "http_headers": {"Accept-Language": "en-US,en;q=0.9"},
    }

    ffmpeg_path = find_ffmpeg()
    if ffmpeg_path:
        opts["ffmpeg_location"] = str(Path(ffmpeg_path).parent)

    if cookie_file and isinstance(cookie_file, str) and cookie_file.strip():
        opts["cookiefile"] = cookie_file.strip()
    elif cookies_from_browser and isinstance(cookies_from_browser, str):
        browser = cookies_from_browser.strip().lower()
        if browser in SUPPORTED_COOKIE_BROWSERS:
            opts["cookiesfrombrowser"] = (browser,)

    if mode == "video":
        opts["format"] = VIDEO_QUALITY_MAP.get(quality, VIDEO_QUALITY_MAP["Best"])
        opts["merge_output_format"] = container
        if container == "mp4":
            opts["format_sort"] = ["res", "ext:mp4:m4a"]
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


def classify_download_error(raw_msg: str, has_cookies: bool = False) -> str:
    """Map raw yt-dlp DownloadError text into a clean, actionable message."""
    msg = strip_ansi(raw_msg)
    lower = msg.lower()

    if "cancelled by user" in lower:
        return "Cancelled."

    if (
        ("cookie" in lower and (
            "could not copy" in lower
            or "permission denied" in lower
            or "database" in lower
        ))
        or "dpapi" in lower
        or "app-bound" in lower
        or "failed to decrypt" in lower
    ):
        return (
            "Could not read browser cookies (browser may be open or encrypted). "
            "Close the browser and retry, or load a cookies.txt file instead."
        )

    auth_markers = (
        "private video",
        "sign in",
        "login required",
        "logged-in",
        "registered users only",
        "authentication",
        "empty media response",
        "nsfw",
        "age-restricted",
        "http error 401",
        "http error 403",
        "http error 429",
        "rate-limit",
        "rate limit",
        "cookies-from-browser",
    )
    if any(marker in lower for marker in auth_markers):
        if has_cookies:
            return (
                "Content is private, restricted, or rate-limited even with cookies. "
                "Ensure you are logged in to this platform in the selected browser or cookies.txt."
            )
        return (
            "Content is private, age-restricted, or requires login. "
            "Select a browser under Cookies (or load a cookies.txt file) and try again."
        )

    if any(marker in lower for marker in ("no video", "there is no video", "no media found")):
        return (
            "No downloadable video or audio was found in this post "
            "(it may be an image-only post)."
        )

    if "requested format is not available" in lower:
        return (
            "Requested quality/format is not available for this media. "
            "Try selecting 'Best' quality."
        )

    if "unsupported url" in lower:
        return "This URL/site is not supported."

    return f"Download failed: {msg}"


class DownloadWorker(threading.Thread):
    """
    Runs the actual yt-dlp download on a background thread so the GUI never
    freezes. Communicates back to the main thread exclusively through a
    thread-safe queue: the GUI polls this queue via `after()`.
    """

    def __init__(
        self,
        url: str,
        mode: str,
        container: str,
        quality: str,
        output_dir: str,
        msg_queue: queue.Queue,
        cookies_from_browser: str | None = None,
        cookie_file: str | None = None,
    ):
        super().__init__(daemon=True)
        self.url = url
        self.mode = mode
        self.container = container
        self.quality = quality
        self.output_dir = output_dir
        self.queue = msg_queue
        self.cookies_from_browser = cookies_from_browser
        self.cookie_file = cookie_file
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
        # 1. Validate URL, cookie path, output directory, and dependencies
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

        resolved_cookie_file: str | None = None
        if self.cookie_file:
            if not isinstance(self.cookie_file, str) or "\x00" in self.cookie_file:
                self.queue.put({
                    "type": "done",
                    "success": False,
                    "msg": "Invalid cookies file path.",
                })
                return
            cookie_path = Path(self.cookie_file).expanduser().resolve()
            if not cookie_path.is_file():
                self.queue.put({
                    "type": "done",
                    "success": False,
                    "msg": f"Cookies file not found: {cookie_path}",
                })
                return
            resolved_cookie_file = str(cookie_path)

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

        # 2. Normalize social URLs and download directly (single request with noplaylist: True)
        target_url = normalize_url(self.url)
        has_cookies = bool(self.cookies_from_browser or resolved_cookie_file)

        self.queue.put({"type": "status", "msg": "Resolving URL..."})
        try:
            opts = build_ydl_opts(
                self.mode,
                self.container,
                self.quality,
                str(out_path),
                self._hook,
                cookies_from_browser=self.cookies_from_browser,
                cookie_file=resolved_cookie_file,
            )
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.download([target_url])
        except yt_dlp.utils.DownloadError as e:
            self.queue.put({
                "type": "done",
                "success": False,
                "msg": classify_download_error(str(e), has_cookies=has_cookies),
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
