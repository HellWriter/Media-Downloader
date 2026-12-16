# Media Downloader

A simple desktop GUI for downloading video and audio from the web, built on top of [yt-dlp](https://github.com/yt-dlp/yt-dlp). Pick a format and quality, choose an output folder, and watch progress in a live status log.

Two GUI versions are included, styled in a classic Windows 7 light desktop aesthetic:

- **`src/dashboard_tk.py`** - built with Python's built-in `tkinter`/`ttk` using the native Windows 7/Vista theme (used for the standalone portable `.exe`; no extra GUI dependency required).
- **`src/dashboard.py`** - built with [CustomTkinter](https://github.com/TomSchimansky/CustomTkinter) using a matching Windows 7 light theme.
- **`src/media_downloader.py`** - shared core download module imported by both GUIs.

## Features

- Paste a URL (YouTube, Instagram, Facebook, X/Twitter, TikTok, SoundCloud, etc.) and download video or audio-only
- Format/quality selection with automatic fallback for single-stream social videos
- Optional browser cookies (`--cookies-from-browser`) or Netscape `cookies.txt` support for login-walled social posts
- Output directory picker
- Live progress bar and status log
- Runs downloads in a background thread so the UI never freezes

## Requirements

- Python 3.9+
- [yt-dlp](https://pypi.org/project/yt-dlp/)
- [customtkinter](https://pypi.org/project/customtkinter/) (only needed for `src/dashboard.py`)
- `ffmpeg` installed and available on your system PATH (required by yt-dlp for merging/converting formats)

## Installation

```bash
git clone https://github.com/HellWriter/Media-Downloader.git
cd Media-Downloader
pip install -r requirements.txt
```

Or if you only want the plain-Tkinter version (`src/dashboard_tk.py`), you only need:

```bash
pip install yt-dlp
```

## Usage

Run the CustomTkinter version:

```bash
python src/dashboard.py
# or: python -m src.dashboard
```

Or the plain-Tkinter version (no extra GUI library needed):

```bash
python src/dashboard_tk.py
# or: python -m src.dashboard_tk
```

1. Paste the video/audio URL into the input field.
2. Choose a format and quality.
3. Pick an output folder (defaults to `downloads/`).
4. *(Optional)* If downloading from Instagram, Facebook, or X/Twitter requires login or hits a rate limit, choose your browser under **Cookies** (or select a Netscape `cookies.txt` file).
   - *Windows Chrome/Edge note:* Newer Chromium browsers lock/encrypt their cookie database while running. If reading Chrome/Edge cookies fails, close the browser completely and retry, use Firefox, or export a `cookies.txt` file.
5. Click download and watch progress in the status log.

## Project structure

```
media-downloader/
├── scripts/
│   └── build_portable.ps1    # PyInstaller build script for MediaDownloader.exe
├── src/
│   ├── __init__.py
│   ├── dashboard.py          # CustomTkinter GUI (Windows 7 light style)
│   ├── dashboard_tk.py       # Native Windows 7 Tkinter/ttk GUI
│   └── media_downloader.py   # Shared core download logic (yt-dlp + worker)
├── tests/
│   ├── __init__.py
│   └── test_media_downloader.py  # Offline unit tests (unittest)
├── downloads/                # Default output folder for downloaded files
├── sampah/                   # Folder for unused/temporary non-project files
├── requirements.txt          # Python package dependencies
├── LICENSE                   # MIT License
└── README.md
```

## Portable Executable (Windows)

Build a standalone portable `MediaDownloader.exe` (no Python installation required on the target PC) using [PyInstaller](https://pyinstaller.org/):

```powershell
pip install pyinstaller yt-dlp
.\scripts\build_portable.ps1
```

This creates `dist\MediaDownloader.exe`.

- **Portable downloads folder:** When running `MediaDownloader.exe`, downloads default to a `downloads\` folder right next to the `.exe`.
- **Portable FFmpeg:** If the target Windows PC does not have `ffmpeg` on its system `PATH`, place `ffmpeg.exe` directly beside `MediaDownloader.exe` (or inside `ffmpeg\ffmpeg.exe` / `ffmpeg\bin\ffmpeg.exe`)—the app detects it automatically.

## Testing

Run the unit test suite (requires only Python's standard library):

```bash
python -m unittest discover -s tests -v
```

## Security & Privacy

- **Strict URL & SSRF validation:** Only public `http://` and `https://` URLs are accepted; embedded credentials (`user:pass@`), control characters, `localhost`, `.local`/`.localhost`, loopback, private, and link-local IP ranges are blocked before invoking `yt-dlp`.
- **Log privacy redaction:** Embedded credentials and sensitive query parameters (such as `token`, `sig`, `auth`, `api_key`, `password`, and `session`) are redacted in the UI activity log.
- **Safe subprocess & filename handling:** TLS certificate verification remains enabled (`nocheckcertificate: False`), ANSI escape sequences are stripped from progress/error output, and filenames are sanitized for Windows with bounded title length.
- **No telemetry or automatic cookie harvesting:** The app does not collect analytics, store credentials, or read browser cookies unless you explicitly choose a browser or `cookies.txt` file in the **Cookies** selector. Local downloads, `.part`/`.ytdl` temp files, `.env` files, and `cookies.txt` are excluded by `.gitignore`.

## Notes

- Contents of `downloads/` and `sampah/` are ignored by git (see `.gitignore`) so local downloads and unused files never get committed.
- Respect copyright and the terms of service of whatever site you're downloading from.

## License

MIT
