# Media Downloader

A simple desktop GUI for downloading video and audio from the web, built on top of [yt-dlp](https://github.com/yt-dlp/yt-dlp). Pick a format and quality, choose an output folder, and watch progress in a live status log.

Two GUI versions are included:

- **`dashboard.py`** - built with [CustomTkinter](https://github.com/TomSchimansky/CustomTkinter) for a modern look.
- **`dashboard_tk.py`** - built with Python's built-in `tkinter`/`ttk`, no extra GUI dependency required.
- **`media_downloader.py`** - shared core download module imported by both GUIs.

## Features

- Paste a URL and download video or audio-only
- Format/quality selection
- Output directory picker
- Live progress bar and status log
- Runs downloads in a background thread so the UI never freezes

## Requirements

- Python 3.9+
- [yt-dlp](https://pypi.org/project/yt-dlp/)
- [customtkinter](https://pypi.org/project/customtkinter/) (only needed for `dashboard.py` / `media_downloader.py`)
- `ffmpeg` installed and available on your system PATH (required by yt-dlp for merging/converting formats)

## Installation

```bash
git clone https://github.com/HellWriter/Media-Downloader.git
cd Media-Downloader
pip install -r requirements.txt
```

Or if you only want the plain-Tkinter version (`dashboard_tk.py`), you only need:

```bash
pip install yt-dlp
```

## Usage

Run the CustomTkinter version:

```bash
python dashboard.py
```

Or the plain-Tkinter version (no extra GUI library needed):

```bash
python dashboard_tk.py
```

1. Paste the video/audio URL into the input field.
2. Choose a format and quality.
3. Pick an output folder (defaults to `downloads/`).
4. Click download and watch progress in the status log.

## Project structure

```
media-downloader/
├── dashboard.py          # CustomTkinter GUI
├── dashboard_tk.py       # Tkinter-only GUI (no external GUI deps)
├── media_downloader.py   # Shared core download logic (yt-dlp + worker)
├── requirements.txt      # Python package dependencies
├── LICENSE               # MIT License
├── tests/
│   └── test_media_downloader.py  # Offline unit tests (unittest)
├── downloads/            # Default output folder for downloaded files
└── README.md
```

## Testing

Run the unit test suite (requires only Python's standard library):

```bash
python -m unittest discover -s tests -v
```

## Security & Privacy

- **Strict URL & SSRF validation:** Only public `http://` and `https://` URLs are accepted; embedded credentials (`user:pass@`), control characters, `localhost`, `.local`/`.localhost`, loopback, private, and link-local IP ranges are blocked before invoking `yt-dlp`.
- **Log privacy redaction:** Embedded credentials and sensitive query parameters (such as `token`, `sig`, `auth`, `api_key`, `password`, and `session`) are redacted in the UI activity log.
- **Safe subprocess & filename handling:** TLS certificate verification remains enabled (`nocheckcertificate: False`), ANSI escape sequences are stripped from progress/error output, and filenames are sanitized for Windows with bounded title length.
- **No telemetry or browser cookie harvesting:** The app does not collect analytics, store credentials, or read browser cookies. Local downloads, `.part`/`.ytdl` temp files, `.env` files, and `cookies.txt` are excluded by `.gitignore`.

## Notes

- Downloaded files are ignored by git (see `.gitignore`) so your local downloads never get committed.
- Respect copyright and the terms of service of whatever site you're downloading from.

## License

MIT
