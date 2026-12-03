from __future__ import annotations

import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import build_nuitka
from bilibili_drops_miner.gui_parts import browser_sniffer
from bilibili_drops_miner.gui_parts.browser_driver import BrowserPreparationCancelled


class BrowserLifecycleTests(unittest.TestCase):
    def run_sniffer(self, *, timeout=False, cancel_when_ready=False):
        from selenium.common.exceptions import TimeoutException

        driver = Mock()
        driver.window_handles = ["fixture"]
        driver.current_url = "https://live.bilibili.com/123"
        driver.page_source = "fixture HTML"
        if timeout:
            driver.get.side_effect = TimeoutException("synthetic timeout")
        cancel = threading.Event()
        errors, pages, ready, finished = [], [], [], []

        def browser_ready():
            ready.append(True)
            if cancel_when_ready:
                cancel.set()

        with patch.object(browser_sniffer, "browser_try_order", return_value=("chrome",)), \
             patch.object(browser_sniffer, "find_browser", return_value=True), \
             patch.object(browser_sniffer, "find_browser_binary", return_value=None), \
             patch.object(browser_sniffer, "prepare_driver"), \
             patch("selenium.webdriver.Chrome", return_value=driver) as launch:
            worker = browser_sniffer.start_browser_sniff(
                None, "fixture", initial_url=driver.current_url, mute_audio=True,
                on_page_html=lambda html, url: pages.append((html, url)) or True,
                on_error=lambda *args: errors.append(args),
                on_browser_ready=browser_ready,
                on_finished=lambda: finished.append(True),
                cancel_event=cancel,
            )
            worker.join(timeout=5)
            if worker.is_alive():
                cancel.set()
                worker.join(timeout=5)
                self.fail("Sniffer did not finish within its test budget")
        self.assertEqual(errors, [])
        self.assertEqual(ready, [True])
        self.assertEqual(finished, [True])
        driver.set_page_load_timeout.assert_called_once_with(30)
        driver.get.assert_called_once_with(driver.current_url)
        driver.quit.assert_called_once()
        # Preserve fork's mute and command-line extension loading workaround.
        args = launch.call_args.kwargs["options"].arguments
        self.assertIn("--mute-audio", args)
        self.assertTrue(any(arg.startswith("--load-extension=") for arg in args))
        driver.webextension.install.assert_not_called()
        return pages

    def test_page_timeout_still_allows_html_task_discovery(self):
        self.assertEqual(self.run_sniffer(timeout=True), [
            ("fixture HTML", "https://live.bilibili.com/123")
        ])

    def test_cancel_after_browser_ready_skips_capture_and_quits(self):
        self.assertEqual(self.run_sniffer(cancel_when_ready=True), [])

    def test_windows_cancel_does_not_retry_another_manager(self):
        cancel = threading.Event()
        with patch.object(browser_sniffer, "_selenium_cache_path", return_value=None), \
             patch("selenium.webdriver.common.selenium_manager.SeleniumManager._get_binary", return_value="manager"), \
             patch.object(browser_sniffer, "run_manager", side_effect=BrowserPreparationCancelled) as run:
            with self.assertRaises(BrowserPreparationCancelled):
                browser_sniffer.resolve_windows_webdriver("chrome", "chrome.exe", cancel_event=cancel)
        self.assertEqual(run.call_count, 1)
        self.assertIs(run.call_args.args[2], cancel)

    def test_windows_rejects_old_cache_then_accepts_matching_online_driver(self):
        with tempfile.TemporaryDirectory() as directory:
            old, new = Path(directory) / "old.exe", Path(directory) / "new.exe"
            old.touch()
            new.touch()
            with patch.object(browser_sniffer, "_selenium_cache_path", return_value=None), \
                 patch("selenium.webdriver.common.selenium_manager.SeleniumManager._get_binary", return_value="manager"), \
                 patch.object(browser_sniffer, "run_manager", side_effect=[{"driver_path": str(old)}, {"driver_path": str(new)}]), \
                 patch.object(browser_sniffer, "_windows_file_major_version", side_effect=[154, 148, 154, 154]):
                self.assertEqual(browser_sniffer.resolve_windows_webdriver("chrome", "chrome.exe"), str(new))


class BuildIntegrationTests(unittest.TestCase):
    def test_slim_build_keeps_fork_windows_flags_without_compiling(self):
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(build_nuitka, "CACHE_DIR", Path(directory) / "cache"), \
             patch.object(build_nuitka.sys, "platform", "win32"), \
             patch.object(build_nuitka.subprocess, "check_call", side_effect=RuntimeError("test stops before compiler")) as compile_call:
            with self.assertRaisesRegex(RuntimeError, "test stops"):
                build_nuitka.build("bilibili_gui.py", "Bilibili Drops Miner", windowed=True)
        args = compile_call.call_args.args[0]
        for value in (
            "--jobs=1", "--low-memory", "--windows-console-mode=attach",
            "--include-data-dir=chrome_extension=chrome_extension",
            "--include-package=selenium.webdriver.chrome",
            "--include-package=selenium.webdriver.edge",
            "--nofollow-import-to=selenium.webdriver.common.devtools",
        ):
            self.assertIn(value, args)
        self.assertNotIn("--include-package=selenium", args)
        self.assertTrue(any(arg.startswith("--report=") for arg in args))
