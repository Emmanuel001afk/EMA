"""Portable webview window tests: no window is ever opened here."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ema_windows import webview_window as wv


class WebviewWindowTests(unittest.TestCase):
    def test_search_url_is_https_and_quoted(self):
        self.assertEqual(
            wv.search_url("python tutorials"),
            "https://www.google.com/search?q=python+tutorials",
        )
        self.assertTrue(wv.search_url("c++ & you").startswith("https://"))

    def test_child_argv_uses_frozen_exe_or_source_module(self):
        url = "https://www.google.com/search?q=x"
        with mock.patch.object(sys, "frozen", True, create=True):
            self.assertEqual(wv.argv_for(url), [sys.executable, "--webview-url", url])
        self.assertEqual(
            wv.argv_for(url),
            [sys.executable, "-m", "ema_windows", "--webview-url", url],
        )

    def test_runtime_check_is_false_off_windows(self):
        if sys.platform != "win32":
            self.assertFalse(wv.webview2_runtime_present())

    def test_spawn_refuses_non_http_urls(self):
        self.assertFalse(wv.spawn("javascript:alert(1)"))
        self.assertFalse(wv.spawn("file:///C:/secret"))

    def test_spawn_reports_child_start_failure(self):
        with mock.patch.object(wv.subprocess, "Popen", side_effect=OSError("nope")):
            self.assertFalse(wv.spawn("https://example.com/"))

    @mock.patch.object(wv, "spawn", return_value=True)
    @mock.patch.object(wv, "webview2_runtime_present", return_value=True)
    def test_open_search_prefers_native_webview(self, _runtime, _spawn):
        ok, message = wv.open_search("ema desktop")
        self.assertTrue(ok)
        self.assertIn("webview window", message)
        self.assertIn("have not been inspected", message)

    @mock.patch("webbrowser.open", return_value=True)
    @mock.patch.object(wv, "webview2_runtime_present", return_value=False)
    def test_open_search_falls_back_to_browser(self, _runtime, browser_open):
        ok, message = wv.open_search("ema desktop")
        self.assertTrue(ok)
        self.assertIn("your browser", message)
        url = browser_open.call_args[0][0]
        self.assertEqual(url, "https://www.google.com/search?q=ema+desktop")

    @mock.patch("webbrowser.open", return_value=False)
    @mock.patch.object(wv, "webview2_runtime_present", return_value=False)
    def test_open_search_reports_failure_honestly(self, _runtime, _browser):
        ok, message = wv.open_search("ema desktop")
        self.assertFalse(ok)
        self.assertIn("requested in your browser", message)

    def test_child_main_rejects_bad_arguments(self):
        self.assertEqual(wv.main([]), 2)
        self.assertEqual(wv.main(["--webview-url", "javascript:alert(1)"]), 2)


if __name__ == "__main__":
    unittest.main()
