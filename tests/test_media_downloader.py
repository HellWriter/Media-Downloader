"""Unit tests for the framework-agnostic core in media_downloader.py."""

from __future__ import annotations

import os
import queue
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from src import media_downloader as md


class FakeDownloadError(Exception):
    """Stand-in for yt_dlp.utils.DownloadError in offline tests."""


def make_fake_yt_dlp(download_side_effect=None):
    """Build a minimal mock yt_dlp module supporting YoutubeDL context usage."""
    recorded_calls = []

    class FakeYoutubeDL:
        def __init__(self, opts):
            self.opts = opts
            recorded_calls.append({"init_opts": opts, "urls": []})

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def download(self, urls):
            recorded_calls[-1]["urls"].extend(urls)
            if download_side_effect is not None:
                return download_side_effect(self.opts, urls)
            return 0

    fake_module = types.SimpleNamespace(
        YoutubeDL=FakeYoutubeDL,
        utils=types.SimpleNamespace(DownloadError=FakeDownloadError),
    )
    return fake_module, recorded_calls


def drain_queue(msg_queue: queue.Queue) -> list[dict]:
    items = []
    while True:
        try:
            items.append(msg_queue.get_nowait())
        except queue.Empty:
            break
    return items


class TestUrlValidation(unittest.TestCase):
    def test_accepts_valid_public_urls(self):
        valid_urls = [
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "https://youtu.be/dQw4w9WgXcQ?t=42",
            "https://www.tiktok.com/@creator.name/video/1234567890?lang=en",
            "https://www.youtube.com/@SomeChannel/videos",
            "https://soundcloud.com/artist/track-name#t=0:30",
            "http://example.com:8080/media/file.mp4?a=1&b=2",
            "https://example.com/caf%C3%A9/video",
            "https://8.8.8.8/media.mp4",
        ]
        for url in valid_urls:
            with self.subTest(url=url):
                self.assertTrue(md.is_valid_url(url))

    def test_rejects_unsafe_or_invalid_urls(self):
        invalid_urls = [
            "",
            "   ",
            "not-a-url",
            "www.youtube.com/watch?v=123",
            "file:///etc/passwd",
            "ftp://example.com/video.mp4",
            "javascript:alert(1)",
            "https://user:pass@example.com/video",
            "https://token@example.com/video",
            "http://localhost/video",
            "http://localhost:8000/video",
            "http://printer.local/stream",
            "http://sub.localhost/stream",
            "http://127.0.0.1/video",
            "http://[::1]/video",
            "http://10.0.0.1/video",
            "http://192.168.1.10/video",
            "http://169.254.169.254/latest/meta-data/",
            "http://0.0.0.0/video",
            "https://example.com/video\nnextline",
            "https://example.com/has space",
            "https://[example.com]/video",
            "https://singlelabel/video",
        ]
        for url in invalid_urls:
            with self.subTest(url=url):
                self.assertFalse(md.is_valid_url(url))


class TestSanitizeAndAnsi(unittest.TestCase):
    def test_sanitize_url_for_log_redacts_sensitive_params_and_userinfo(self):
        raw = (
            "https://alice:s3cr3t@example.com:8443/watch"
            "?v=abc123&token=tok1&sig=sig2&auth=a3&api_key=k4&password=p5&session=s6&t=10"
        )
        cleaned = md.sanitize_url_for_log(raw)
        self.assertNotIn("alice", cleaned)
        self.assertNotIn("s3cr3t", cleaned)
        self.assertNotIn("tok1", cleaned)
        self.assertNotIn("sig2", cleaned)
        self.assertNotIn("a3", cleaned)
        self.assertNotIn("k4", cleaned)
        self.assertNotIn("p5", cleaned)
        self.assertNotIn("s6", cleaned)
        self.assertIn("v=abc123", cleaned)
        self.assertIn("t=10", cleaned)
        self.assertIn("[REDACTED]", cleaned)
        self.assertTrue(cleaned.startswith("https://example.com:8443/watch?"))

    def test_sanitize_url_for_log_handles_invalid_inputs(self):
        self.assertEqual(md.sanitize_url_for_log(""), "[invalid-url]")
        self.assertEqual(md.sanitize_url_for_log("not a url"), "[invalid-url]")

    def test_strip_ansi_removes_escape_codes(self):
        colored = "\x1b[0;32m12.3MiB/s\x1b[0m ETA \x1b[1;33m00:05\x1b[0m"
        self.assertEqual(md.strip_ansi(colored), "12.3MiB/s ETA 00:05")


class TestNormalizeUrl(unittest.TestCase):
    def test_normalizes_social_media_hosts_and_strips_tracking_params(self):
        cases = [
            (
                "https://instagr.am/reel/Cx123/?igsh=abc&utm_source=ig",
                "https://www.instagram.com/reel/Cx123/",
            ),
            (
                "https://m.instagram.com/p/Cx123/?igshid=xyz",
                "https://www.instagram.com/p/Cx123/",
            ),
            (
                "https://m.facebook.com/watch/?v=12345&fbclid=IwAR0&mibextid=abc",
                "https://www.facebook.com/watch/?v=12345",
            ),
            (
                "https://web.facebook.com/reel/987654/?rdid=xyz&share_url=foo",
                "https://www.facebook.com/reel/987654/",
            ),
            (
                "https://fb.watch/abc123XYZ/",
                "https://fb.watch/abc123XYZ/",
            ),
            (
                "https://mobile.x.com/user/status/12345?s=20&t=abc&utm_medium=share",
                "https://x.com/user/status/12345",
            ),
            (
                "https://vxtwitter.com/user/status/12345?s=20",
                "https://x.com/user/status/12345",
            ),
            (
                "https://fxtwitter.com/user/status/12345",
                "https://x.com/user/status/12345",
            ),
            (
                "https://fixupx.com/user/status/12345?ref_src=twsrc",
                "https://x.com/user/status/12345",
            ),
            (
                "https://tiktok.com/@creator/video/712345?_t=1&_r=2&is_from_webapp=1",
                "https://www.tiktok.com/@creator/video/712345",
            ),
            (
                "https://m.tiktok.com/v/712345.html?_t=99",
                "https://www.tiktok.com/@_/video/712345",
            ),
            (
                "https://vm.tiktok.com/ZM12345/",
                "https://vm.tiktok.com/ZM12345/",
            ),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                self.assertEqual(md.normalize_url(raw), expected)

    def test_leaves_youtube_and_other_hosts_untouched(self):
        yt_url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=42s"
        self.assertEqual(md.normalize_url(f"  <{yt_url}>  "), yt_url)


class TestBuildYdlOpts(unittest.TestCase):
    def test_video_mode_options(self):
        hook = lambda d: None
        opts = md.build_ydl_opts("video", "mkv", "1080p", "/tmp/out", hook)
        self.assertEqual(opts["outtmpl"], os.path.join("/tmp/out", "%(title).150s.%(ext)s"))
        self.assertEqual(opts["format"], md.VIDEO_QUALITY_MAP["1080p"])
        self.assertTrue(opts["format"].endswith("/best"))
        self.assertEqual(opts["merge_output_format"], "mkv")
        self.assertNotIn("format_sort", opts)
        self.assertTrue(opts["noplaylist"])
        self.assertTrue(opts["no_color"])
        self.assertTrue(opts["windowsfilenames"])
        self.assertFalse(opts["nocheckcertificate"])
        self.assertEqual(opts["extractor_retries"], 3)
        self.assertTrue(opts["geo_bypass"])
        self.assertEqual(opts["concurrent_fragment_downloads"], 4)
        self.assertEqual(opts["http_headers"], {"Accept-Language": "en-US,en;q=0.9"})
        self.assertEqual(opts["progress_hooks"], [hook])
        self.assertNotIn("cookiesfrombrowser", opts)
        self.assertNotIn("cookiefile", opts)

    def test_video_mp4_sets_format_sort_and_fallbacks(self):
        for q in ("1080p", "720p", "480p"):
            self.assertTrue(md.VIDEO_QUALITY_MAP[q].endswith("/best"))
        opts = md.build_ydl_opts("video", "mp4", "720p", "/tmp/out", lambda d: None)
        self.assertEqual(opts["format_sort"], ["res", "ext:mp4:m4a"])

    def test_cookie_options_browser_and_file(self):
        browser_opts = md.build_ydl_opts(
            "video", "mp4", "Best", "/tmp/out", lambda d: None, cookies_from_browser="Firefox"
        )
        self.assertEqual(browser_opts["cookiesfrombrowser"], ("firefox",))
        self.assertNotIn("cookiefile", browser_opts)

        file_opts = md.build_ydl_opts(
            "video",
            "mp4",
            "Best",
            "/tmp/out",
            lambda d: None,
            cookies_from_browser="chrome",
            cookie_file="/tmp/cookies.txt",
        )
        self.assertEqual(file_opts["cookiefile"], "/tmp/cookies.txt")
        self.assertNotIn("cookiesfrombrowser", file_opts)

        invalid_browser = md.build_ydl_opts(
            "video", "mp4", "Best", "/tmp/out", lambda d: None, cookies_from_browser="unknown"
        )
        self.assertNotIn("cookiesfrombrowser", invalid_browser)

    def test_video_quality_fallback_to_best(self):
        opts = md.build_ydl_opts("video", "mp4", "Unknown", "/tmp/out", lambda d: None)
        self.assertEqual(opts["format"], md.VIDEO_QUALITY_MAP["Best"])

    def test_audio_mp3_includes_preferredquality(self):
        opts = md.build_ydl_opts("audio", "mp3", "192kbps", "/tmp/out", lambda d: None)
        self.assertEqual(opts["format"], "bestaudio/best")
        self.assertEqual(
            opts["postprocessors"],
            [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }],
        )

    def test_audio_wav_omits_preferredquality(self):
        opts = md.build_ydl_opts("audio", "wav", "320kbps", "/tmp/out", lambda d: None)
        self.assertEqual(
            opts["postprocessors"],
            [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": "wav",
            }],
        )


class TestDownloadWorker(unittest.TestCase):
    def test_invalid_url_fails_fast(self):
        q = queue.Queue()
        worker = md.DownloadWorker("http://127.0.0.1/test", "video", "mp4", "Best", ".", q)
        worker.run()
        msgs = drain_queue(q)
        self.assertEqual(len(msgs), 1)
        self.assertEqual(msgs[0]["type"], "done")
        self.assertFalse(msgs[0]["success"])
        self.assertIn("Invalid URL", msgs[0]["msg"])

    def test_missing_yt_dlp_reports_error(self):
        q = queue.Queue()
        worker = md.DownloadWorker("https://example.com/v", "video", "mp4", "Best", ".", q)
        with mock.patch.object(md, "yt_dlp", None):
            worker.run()
        msgs = drain_queue(q)
        self.assertFalse(msgs[-1]["success"])
        self.assertIn("yt-dlp is not installed", msgs[-1]["msg"])

    def test_missing_ffmpeg_reports_error(self):
        q = queue.Queue()
        fake_yt, _ = make_fake_yt_dlp()
        with tempfile.TemporaryDirectory() as tmpdir:
            worker = md.DownloadWorker(
                "https://example.com/v", "video", "mp4", "Best", tmpdir, q
            )
            with mock.patch.object(md, "yt_dlp", fake_yt), mock.patch.object(
                md, "check_ffmpeg_available", return_value=False
            ):
                worker.run()
        msgs = drain_queue(q)
        self.assertFalse(msgs[-1]["success"])
        self.assertIn("FFmpeg not found", msgs[-1]["msg"])

    def test_output_path_as_regular_file_fails(self):
        q = queue.Queue()
        fake_yt, _ = make_fake_yt_dlp()
        with tempfile.NamedTemporaryFile() as tmpfile:
            worker = md.DownloadWorker(
                "https://example.com/v", "video", "mp4", "Best", tmpfile.name, q
            )
            with mock.patch.object(md, "yt_dlp", fake_yt), mock.patch.object(
                md, "check_ffmpeg_available", return_value=True
            ):
                worker.run()
        msgs = drain_queue(q)
        self.assertFalse(msgs[-1]["success"])
        self.assertIn("not a directory", msgs[-1]["msg"])

    def test_cancelled_before_download_starts(self):
        q = queue.Queue()
        fake_yt, calls = make_fake_yt_dlp()
        with tempfile.TemporaryDirectory() as tmpdir:
            worker = md.DownloadWorker(
                "https://example.com/v", "video", "mp4", "Best", tmpdir, q
            )
            worker.cancel()
            with mock.patch.object(md, "yt_dlp", fake_yt), mock.patch.object(
                md, "check_ffmpeg_available", return_value=True
            ):
                worker.run()
        msgs = drain_queue(q)
        self.assertEqual(calls, [])
        self.assertEqual(msgs[-1], {"type": "done", "success": False, "msg": "Cancelled."})

    def test_successful_download_single_request_and_ansi_safe_progress(self):
        def side_effect(opts, urls):
            hook = opts["progress_hooks"][0]
            hook({
                "status": "downloading",
                "total_bytes": 1000,
                "downloaded_bytes": 500,
                "_speed_str": None,
                "_eta_str": "\x1b[33m00:05\x1b[0m",
                "filename": "/tmp/\x1b[31mclip.mp4\x1b[0m",
                "info_dict": {"title": "\x1b[36mSample Video\x1b[0m"},
            })
            hook({
                "status": "downloading",
                "total_bytes": 1000,
                "downloaded_bytes": 1000,
                "_speed_str": "\x1b[32m 2.0MiB/s \x1b[0m",
                "_eta_str": None,
                "filename": "/tmp/clip.mp4",
                "info_dict": {"title": "Sample Video"},
            })
            hook({"status": "finished", "info_dict": {"title": "Sample Video"}})
            return 0

        q = queue.Queue()
        fake_yt, calls = make_fake_yt_dlp(side_effect)
        with tempfile.TemporaryDirectory() as tmpdir:
            worker = md.DownloadWorker(
                "https://example.com/watch?v=1", "video", "mp4", "Best", tmpdir, q
            )
            with mock.patch.object(md, "yt_dlp", fake_yt), mock.patch.object(
                md, "check_ffmpeg_available", return_value=True
            ):
                worker.run()
            expected_dir = str(Path(tmpdir).resolve())

        msgs = drain_queue(q)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["urls"], ["https://example.com/watch?v=1"])

        found_msgs = [m for m in msgs if m.get("type") == "status" and m["msg"].startswith("Found:")]
        self.assertEqual(found_msgs, [{"type": "status", "msg": "Found: Sample Video"}])

        progress_msgs = [m for m in msgs if m.get("type") == "progress"]
        self.assertEqual(len(progress_msgs), 2)
        self.assertEqual(progress_msgs[0]["speed"], "N/A")
        self.assertEqual(progress_msgs[0]["eta"], "00:05")
        self.assertEqual(progress_msgs[0]["filename"], "clip.mp4")
        self.assertEqual(progress_msgs[1]["speed"], "2.0MiB/s")
        self.assertEqual(progress_msgs[1]["eta"], "N/A")

        self.assertEqual(
            msgs[-1],
            {"type": "done", "success": True, "msg": f"Saved to {expected_dir}"},
        )

    def test_download_error_mappings_and_ansi_stripping(self):
        cases = [
            ("Cancelled by user", "Cancelled."),
            (
                "Private video. Sign in if you've been granted access",
                "Content is private, age-restricted, or requires login. "
                "Select a browser under Cookies (or load a cookies.txt file) and try again.",
            ),
            ("Unsupported URL: https://example.com/bad", "This URL/site is not supported."),
            ("\x1b[31mHTTP Error 500: Server Error\x1b[0m", "Download failed: HTTP Error 500: Server Error"),
        ]
        for err_text, expected_msg in cases:
            with self.subTest(err_text=err_text):
                def raise_err(_opts, _urls, msg=err_text):
                    raise FakeDownloadError(msg)

                q = queue.Queue()
                fake_yt, _ = make_fake_yt_dlp(raise_err)
                with tempfile.TemporaryDirectory() as tmpdir:
                    worker = md.DownloadWorker(
                        "https://example.com/v", "video", "mp4", "Best", tmpdir, q
                    )
                    with mock.patch.object(md, "yt_dlp", fake_yt), mock.patch.object(
                        md, "check_ffmpeg_available", return_value=True
                    ):
                        worker.run()
                msgs = drain_queue(q)
                self.assertEqual(
                    msgs[-1],
                    {"type": "done", "success": False, "msg": expected_msg},
                )

    def test_missing_cookie_file_fails_cleanly(self):
        q = queue.Queue()
        fake_yt, calls = make_fake_yt_dlp()
        with tempfile.TemporaryDirectory() as tmpdir:
            missing = os.path.join(tmpdir, "does_not_exist.txt")
            worker = md.DownloadWorker(
                "https://www.instagram.com/reel/Cx123/",
                "video",
                "mp4",
                "Best",
                tmpdir,
                q,
                cookie_file=missing,
            )
            with mock.patch.object(md, "yt_dlp", fake_yt), mock.patch.object(
                md, "check_ffmpeg_available", return_value=True
            ):
                worker.run()
        msgs = drain_queue(q)
        self.assertEqual(calls, [])
        self.assertFalse(msgs[-1]["success"])
        self.assertIn("Cookies file not found", msgs[-1]["msg"])

    def test_worker_normalizes_social_url_and_passes_cookie_file(self):
        q = queue.Queue()
        fake_yt, calls = make_fake_yt_dlp()
        with tempfile.TemporaryDirectory() as tmpdir:
            cookie_path = Path(tmpdir) / "cookies.txt"
            cookie_path.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
            worker = md.DownloadWorker(
                "https://vxtwitter.com/user/status/123?s=20&t=abc",
                "video",
                "mp4",
                "720p",
                tmpdir,
                q,
                cookie_file=str(cookie_path),
            )
            with mock.patch.object(md, "yt_dlp", fake_yt), mock.patch.object(
                md, "check_ffmpeg_available", return_value=True
            ):
                worker.run()
        msgs = drain_queue(q)
        self.assertTrue(msgs[-1]["success"])
        self.assertEqual(calls[0]["urls"], ["https://x.com/user/status/123"])
        self.assertEqual(calls[0]["init_opts"]["cookiefile"], str(cookie_path.resolve()))


class TestClassifyDownloadError(unittest.TestCase):
    def test_social_media_error_classifications(self):
        no_cookie_login = md.classify_download_error(
            "Instagram sent an empty media response. Check if this post is accessible",
            has_cookies=False,
        )
        self.assertIn("Select a browser under Cookies", no_cookie_login)

        with_cookie_login = md.classify_download_error(
            "HTTP Error 403: Forbidden",
            has_cookies=True,
        )
        self.assertIn("even with cookies", with_cookie_login)

        cookie_lock = md.classify_download_error(
            "Could not copy Chrome cookie database. Permission denied",
            has_cookies=True,
        )
        self.assertIn("Close the browser", cookie_lock)

        dpapi_err = md.classify_download_error(
            "Failed to decrypt cookie with DPAPI",
            has_cookies=True,
        )
        self.assertIn("cookies.txt", dpapi_err)

        no_video = md.classify_download_error("There is no video in this tweet")
        self.assertIn("image-only post", no_video)

        fmt_err = md.classify_download_error("ERROR: Requested format is not available")
        self.assertIn("Try selecting 'Best' quality", fmt_err)


class TestPortableHelpers(unittest.TestCase):
    def test_get_app_base_dir_source_and_frozen(self):
        expected_root = Path(md.__file__).resolve().parent.parent
        with mock.patch.object(sys, "frozen", False, create=True):
            self.assertEqual(md.get_app_base_dir(), expected_root)

        with tempfile.TemporaryDirectory() as tmpdir:
            fake_exe = Path(tmpdir) / "MediaDownloader.exe"
            with mock.patch.object(sys, "frozen", True, create=True), mock.patch.object(
                sys, "executable", str(fake_exe)
            ):
                self.assertEqual(md.get_app_base_dir(), Path(tmpdir).resolve())

    def test_find_ffmpeg_prefers_portable_directory_and_sets_ydl_opt(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            app_dir = Path(tmpdir)
            portable_ffmpeg = app_dir / "ffmpeg.exe"
            portable_ffmpeg.write_bytes(b"")

            with mock.patch.object(md, "get_app_base_dir", return_value=app_dir), mock.patch.object(
                sys, "_MEIPASS", None, create=True
            ), mock.patch("shutil.which", return_value=r"C:\Windows\System32\ffmpeg.exe"):
                found = md.find_ffmpeg()
                self.assertEqual(found, str(portable_ffmpeg.resolve()))
                self.assertTrue(md.check_ffmpeg_available())

                opts = md.build_ydl_opts("video", "mp4", "Best", str(app_dir), lambda d: None)
                self.assertEqual(opts["ffmpeg_location"], str(app_dir.resolve()))

    def test_find_ffmpeg_falls_back_to_path_and_none(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            app_dir = Path(tmpdir)
            with mock.patch.object(md, "get_app_base_dir", return_value=app_dir), mock.patch.object(
                sys, "_MEIPASS", None, create=True
            ):
                with mock.patch("shutil.which", return_value=r"C:\ffmpeg\bin\ffmpeg.exe"):
                    self.assertEqual(md.find_ffmpeg(), r"C:\ffmpeg\bin\ffmpeg.exe")
                    opts = md.build_ydl_opts("video", "mp4", "Best", str(app_dir), lambda d: None)
                    self.assertEqual(opts["ffmpeg_location"], r"C:\ffmpeg\bin")

                with mock.patch("shutil.which", return_value=None):
                    self.assertIsNone(md.find_ffmpeg())
                    self.assertFalse(md.check_ffmpeg_available())
                    opts = md.build_ydl_opts("video", "mp4", "Best", str(app_dir), lambda d: None)
                    self.assertNotIn("ffmpeg_location", opts)


if __name__ == "__main__":
    unittest.main()
