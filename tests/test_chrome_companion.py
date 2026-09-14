from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import bilibili_drops_miner.gui_parts.chrome_companion as chrome_companion
from bilibili_drops_miner.gui_parts.chrome_companion import (
    CHROME_COOKIE_SYNC_BASE_URL,
    CHROME_EXTENSION_ID,
    CHROME_EXTENSION_ORIGIN,
    NATIVE_HOST_NAME,
    WINDOWS_NATIVE_HOST_REGISTRY_PATH,
    _read_windows_native_host_registry,
    _register_windows_native_host,
    build_cookie_sync_url,
    build_native_host_manifest,
    chrome_extension_directory,
    chrome_extension_install_directory,
    chrome_native_host_manifest_path,
    ensure_native_messaging_host_registered,
    install_chrome_extension_files,
    native_host_executable_path,
    open_extension_setup,
    register_native_messaging_host,
    verify_native_messaging_host_registration,
)


class ChromeCompanionTests(unittest.TestCase):
    def test_source_extension_is_version_two_with_content_bridge(self) -> None:
        extension_dir = chrome_extension_directory()
        manifest = json.loads(
            extension_dir.joinpath("manifest.json").read_text(encoding="utf-8")
        )
        self.assertEqual(manifest["manifest_version"], 3)
        self.assertEqual(manifest["version"], "2.0.0")
        self.assertIn("cookies", manifest["permissions"])
        self.assertIn("nativeMessaging", manifest["permissions"])
        self.assertTrue(extension_dir.joinpath("background.js").is_file())
        self.assertTrue(extension_dir.joinpath("content.js").is_file())
        self.assertEqual(len(CHROME_EXTENSION_ID), 32)

    def test_install_extension_files_uses_stable_directory(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            destination = Path(temp_dir) / "ChromeExtension"
            destination.mkdir()
            destination.joinpath("sync.js").write_text("old", encoding="utf-8")
            installed = install_chrome_extension_files(destination)
            self.assertEqual(installed, destination.resolve())
            self.assertTrue(installed.joinpath("manifest.json").is_file())
            self.assertTrue(installed.joinpath("content.js").is_file())
            self.assertFalse(installed.joinpath("sync.js").exists())

    def test_windows_extension_install_path_is_user_scoped(self) -> None:
        with patch.object(chrome_companion.sys, "platform", "win32"), patch.dict(
            chrome_companion.os.environ,
            {"LOCALAPPDATA": r"C:\Users\tester\AppData\Local"},
            clear=False,
        ):
            path = chrome_extension_install_directory()
        self.assertEqual(
            path,
            Path(r"C:\Users\tester\AppData\Local")
            / "BiliBiliDropsMiner"
            / "ChromeExtension",
        )

    def test_native_host_manifest_allows_only_companion_extension(self) -> None:
        manifest = build_native_host_manifest("/Applications/Test.app/host")
        self.assertEqual(manifest["name"], NATIVE_HOST_NAME)
        self.assertEqual(manifest["type"], "stdio")
        self.assertEqual(manifest["allowed_origins"], [CHROME_EXTENSION_ORIGIN])

    def test_register_native_host_writes_valid_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            manifest_path = Path(temp_dir) / "native-host.json"
            executable = Path(temp_dir) / "host.exe"
            executable.touch()
            register_native_messaging_host(
                executable_path=executable,
                manifest_path=manifest_path,
            )
            payload = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(payload["allowed_origins"], [CHROME_EXTENSION_ORIGIN])
            self.assertEqual(payload["path"], str(executable.resolve()))

    def test_source_runtime_does_not_register_python_as_native_host(self) -> None:
        with patch.object(
            chrome_companion,
            "_is_packaged_runtime",
            return_value=False,
        ), patch.object(
            chrome_companion,
            "register_native_messaging_host",
        ) as register_host:
            self.assertIsNone(ensure_native_messaging_host_registered())
        register_host.assert_not_called()

    def test_packaged_runtime_uses_running_exe_for_native_host(self) -> None:
        executable = (
            Path(__file__).resolve().parents[1]
            / "dist-nuitka"
            / "Bilibili Drops Miner"
            / "Bilibili Drops Miner.exe"
        )
        if not executable.is_file():
            self.skipTest("packaged EXE is not present in this checkout")
        with patch.object(
            chrome_companion,
            "_is_packaged_runtime",
            return_value=True,
        ), patch.object(
            chrome_companion.sys,
            "executable",
            r"C:\Python312\python.exe",
        ), patch.object(
            chrome_companion.sys,
            "argv",
            [str(executable)],
        ), patch.object(chrome_companion.sys, "platform", "win32"):
            self.assertEqual(native_host_executable_path(), executable)

    def test_cookie_sync_opens_normal_bilibili_url_with_fragment(self) -> None:
        url = build_cookie_sync_url("abc_1234567890abcd")
        self.assertTrue(url.startswith(CHROME_COOKIE_SYNC_BASE_URL + "#"))
        self.assertIn("bdm_cookie_sync=abc_1234567890abcd", url)
        self.assertNotIn("chrome-extension://", url)

    def test_cookie_sync_url_rejects_empty_request_id(self) -> None:
        with self.assertRaises(ValueError):
            build_cookie_sync_url("  ")

    def test_windows_chrome_launch_replaces_all_standard_handles(self) -> None:
        url = "https://www.bilibili.com/#bdm_cookie_sync=test_request_1234"
        chrome = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
        with patch.object(
            chrome_companion.sys,
            "platform",
            "win32",
        ), patch(
            "bilibili_drops_miner.gui_parts.browser_utils.find_browser_binary",
            return_value=chrome,
        ), patch.object(chrome_companion.subprocess, "Popen") as popen:
            chrome_companion._open_chrome_url(url)

        popen.assert_called_once_with(
            [chrome, url],
            stdin=chrome_companion.subprocess.DEVNULL,
            stdout=chrome_companion.subprocess.DEVNULL,
            stderr=chrome_companion.subprocess.DEVNULL,
        )

    def test_windows_native_host_manifest_path_is_user_scoped(self) -> None:
        with patch.object(chrome_companion.sys, "platform", "win32"), patch.dict(
            chrome_companion.os.environ,
            {"LOCALAPPDATA": r"C:\Users\tester\AppData\Local"},
            clear=False,
        ):
            path = chrome_native_host_manifest_path()
        self.assertEqual(
            path,
            Path(r"C:\Users\tester\AppData\Local")
            / "BiliBiliDropsMiner"
            / "NativeMessagingHosts"
            / f"{NATIVE_HOST_NAME}.json",
        )

    def test_windows_registration_writes_and_reads_both_views(self) -> None:
        class FakeKey:
            def __init__(self, access: int) -> None:
                self.access = access

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

        class FakeWinreg:
            HKEY_CURRENT_USER = object()
            KEY_SET_VALUE = 0x0002
            KEY_QUERY_VALUE = 0x0001
            KEY_WOW64_32KEY = 0x0200
            KEY_WOW64_64KEY = 0x0100
            REG_SZ = 1

            def __init__(self) -> None:
                self.values: dict[int, str] = {}
                self.paths: list[str] = []

            def CreateKeyEx(self, _root, path, _reserved, access):
                self.paths.append(path)
                return FakeKey(access)

            def OpenKey(self, _root, path, _reserved, access):
                self.paths.append(path)
                return FakeKey(access)

            def SetValueEx(self, key, _name, _reserved, _type, value):
                self.values[key.access & 0x0300] = value

            def QueryValueEx(self, key, _name):
                return self.values[key.access & 0x0300], self.REG_SZ

            def FlushKey(self, _key):
                pass

        fake_winreg = FakeWinreg()
        manifest_path = Path(r"C:\App\host.json")
        with patch.dict(chrome_companion.sys.modules, {"winreg": fake_winreg}):
            self.assertEqual(
                _register_windows_native_host(manifest_path),
                ("32-bit", "64-bit"),
            )
            self.assertEqual(
                _read_windows_native_host_registry(),
                {"32-bit": str(manifest_path), "64-bit": str(manifest_path)},
            )
        self.assertEqual(
            fake_winreg.paths,
            [WINDOWS_NATIVE_HOST_REGISTRY_PATH] * 4,
        )

    def test_registration_verifier_rejects_missing_registry_value(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            executable = Path(temp_dir) / "host.exe"
            executable.touch()
            manifest_path = Path(temp_dir) / "host.json"
            register_native_messaging_host(
                executable_path=executable,
                manifest_path=manifest_path,
            )
            with patch.object(
                chrome_companion.sys,
                "platform",
                "win32",
            ), patch.object(
                chrome_companion,
                "_read_windows_native_host_registry",
                return_value={"32-bit": None, "64-bit": None},
            ):
                with self.assertRaisesRegex(OSError, "注册表"):
                    verify_native_messaging_host_registration(
                        manifest_path,
                        executable_path=executable,
                    )

    def test_open_extension_setup_installs_files_without_opening_explorer(self) -> None:
        extension_dir = Path(r"C:\Stable\ChromeExtension")
        with patch.object(
            chrome_companion,
            "install_chrome_extension_files",
            return_value=extension_dir,
        ) as install_files, patch.object(
            chrome_companion,
            "_open_chrome_url",
        ) as open_url:
            self.assertEqual(open_extension_setup(), extension_dir)
        install_files.assert_called_once_with()
        open_url.assert_called_once_with("chrome://extensions/")


if __name__ == "__main__":
    unittest.main()
