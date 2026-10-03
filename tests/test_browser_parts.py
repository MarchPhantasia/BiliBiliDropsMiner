from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QMessageBox

from bilibili_drops_miner.gui_parts.browser_actions import BrowserActions
import bilibili_drops_miner.gui_parts.browser_sniffer as browser_sniffer
from bilibili_drops_miner.gui_parts.browser_sniffer import (
    classify_sniff_payload,
    collect_task_groups_from_tabs,
    configure_chromium_audio,
    is_sniff_finished,
    normalize_tab_task_groups,
    resolve_windows_webdriver,
    select_login_cookies,
    task_ids_from_performance_logs,
)
from bilibili_drops_miner.gui_parts.browser_utils import (
    browser_label,
    browser_try_order,
    extract_room_id_from_live_url,
)
from bilibili_drops_miner.gui_parts.extension_builder import (
    build_chrome_network_injector_js,
    build_page_reporter_js,
    write_chrome_extension,
    write_edge_extension,
)
from bilibili_drops_miner.utils import extract_bili_live_task_groups_from_state


def _task_page_state() -> dict:
    return {
        "EraTasklistPc": [
            {"tasklist": [{"taskId": "old-task"}]},
            {
                "tasklist": [
                    {"taskId": "today-a"},
                    {"taskId": "today-b"},
                ]
            },
        ],
        "EvaPositionBox": [
            {"left": 0, "top": 0},
            {"left": 0, "top": 100},
        ],
        "EvaTabs.Panel": [
            {
                "id": "old-panel",
                "tabItem": {"tabItemProps": {"textContent": {"content": "昨天"}}},
            },
            {
                "id": "today-panel",
                "tabItem": {"tabItemProps": {"textContent": {"content": "今天"}}},
            },
        ],
        "EvaTabs": [{"activatedTabPanelId": "today-panel"}],
    }


def _performance_entry(task_ids: str) -> dict:
    return {
        "message": json.dumps(
            {
                "message": {
                    "method": "Network.requestWillBeSent",
                    "params": {
                        "request": {
                            "url": "https://api.bilibili.com/x/task/totalv2"
                            f"?task_ids={task_ids}&csrf=secret"
                        }
                    },
                }
            }
        )
    }


class BrowserUtilsTest(unittest.TestCase):
    def test_extract_room_id_from_live_url(self) -> None:
        self.assertEqual(
            extract_room_id_from_live_url("https://live.bilibili.com/23612045"),
            23612045,
        )
        self.assertEqual(
            extract_room_id_from_live_url("https://live.bilibili.com/blanc/6?x=1"),
            6,
        )
        self.assertEqual(
            extract_room_id_from_live_url("live.bilibili.com/12345"),
            12345,
        )
        self.assertIsNone(extract_room_id_from_live_url("https://www.bilibili.com/"))
        self.assertIsNone(extract_room_id_from_live_url(""))

    def test_browser_try_order_prefers_selected_then_default(self) -> None:
        with patch(
            "bilibili_drops_miner.gui_parts.browser_utils.find_browser",
            side_effect=lambda browser: browser in {"chrome", "edge"},
        ), patch(
            "bilibili_drops_miner.gui_parts.browser_utils.detect_default_browser",
            return_value="edge",
        ):
            self.assertEqual(browser_try_order("chrome"), ("chrome", "edge"))
            self.assertEqual(browser_try_order(None), ("edge", "chrome"))

    def test_browser_label_fallback(self) -> None:
        self.assertEqual(browser_label("chrome"), "Google Chrome")
        self.assertEqual(browser_label("edge"), "Microsoft Edge")
        self.assertEqual(browser_label("other"), "other")

    def test_extract_task_groups_from_runtime_page_state(self) -> None:
        self.assertEqual(
            extract_bili_live_task_groups_from_state(_task_page_state()),
            [
                {"label": "昨天", "task_ids": ["old-task"], "active": False},
                {
                    "label": "今天",
                    "task_ids": ["today-a", "today-b"],
                    "active": True,
                },
            ],
        )

    def test_extract_task_groups_without_position_metadata(self) -> None:
        state = _task_page_state()
        state["EraTasklistPc"].append(
            {"tasklist": [{"taskId": "today-c"}]}
        )
        state["EvaPositionBox"] = []

        self.assertEqual(
            extract_bili_live_task_groups_from_state(state),
            [
                {"label": "昨天", "task_ids": ["old-task"], "active": False},
                {
                    "label": "今天",
                    "task_ids": ["today-a", "today-b", "today-c"],
                    "active": True,
                },
            ],
        )


class ExtensionBuilderTest(unittest.TestCase):
    def test_chrome_network_hook_is_loaded_at_document_start(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            write_chrome_extension(
                temp_dir, port=1234, url_keyword="/x/task/totalv2",
                need_net=True, need_cookie=False, need_page=False,
            )
            manifest = json.loads(Path(temp_dir, "manifest.json").read_text())
            hook = manifest["content_scripts"][0]
            self.assertEqual(hook["run_at"], "document_start")
            self.assertEqual(hook["world"], "MAIN")
            self.assertIn("totalv2", Path(temp_dir, "inject.js").read_text())

    def test_page_reporter_contains_expected_payload_marker(self) -> None:
        script = build_page_reporter_js(54321)

        self.assertIn("http://127.0.0.1:54321/", script)
        self.assertIn("__bili_page__", script)
        self.assertIn("live.bilibili.com", script)

    def test_write_edge_extension_generates_expected_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            write_edge_extension(
                tmpdir,
                port=12345,
                url_keyword="/x/task/totalv2",
                need_net=True,
                need_cookie=True,
                need_page=True,
            )
            ext_dir = Path(tmpdir)

            manifest = json.loads((ext_dir / "manifest.json").read_text())
            self.assertEqual(manifest["manifest_version"], 3)
            self.assertIn("cookies", manifest["permissions"])
            self.assertEqual(manifest["background"], {"service_worker": "background.js"})
            self.assertTrue((ext_dir / "inject.js").exists())
            self.assertTrue((ext_dir / "relay.js").exists())
            self.assertTrue((ext_dir / "page.js").exists())
            self.assertTrue((ext_dir / "background.js").exists())
            self.assertIn("__bili_sniff__", (ext_dir / "inject.js").read_text())
            self.assertIn("/x/task/totalv2", (ext_dir / "inject.js").read_text())
            self.assertIn("__bili_cookies__", (ext_dir / "background.js").read_text())
            self.assertIn("__bili_page__", (ext_dir / "page.js").read_text())

    def test_write_chrome_extension_generates_expected_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            write_chrome_extension(
                tmpdir,
                port=23456,
                url_keyword="/x/task/totalv2",
                need_net=True,
                need_cookie=True,
                need_page=True,
            )
            ext_dir = Path(tmpdir)

            manifest = json.loads((ext_dir / "manifest.json").read_text())
            self.assertEqual(manifest["manifest_version"], 3)
            self.assertIn("scripting", manifest["permissions"])
            self.assertIn("cookies", manifest["permissions"])
            self.assertEqual(manifest["background"], {"service_worker": "background.js"})
            self.assertTrue((ext_dir / "relay.js").exists())
            self.assertTrue((ext_dir / "page.js").exists())
            self.assertTrue((ext_dir / "background.js").exists())
            self.assertIn("__bili_sniff__", (ext_dir / "relay.js").read_text())
            self.assertIn("/x/task/totalv2", (ext_dir / "background.js").read_text())
            self.assertIn("__bili_cookies__", (ext_dir / "background.js").read_text())
            self.assertIn("__bili_page__", (ext_dir / "page.js").read_text())


class BrowserSnifferTest(unittest.TestCase):
    def test_windows_webdriver_manager_does_not_inherit_gui_stdin(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            manager = Path(temp_dir) / "selenium-manager.exe"
            driver = Path(temp_dir) / "msedgedriver.exe"
            manager.touch()
            driver.touch()
            payload = json.dumps(
                {
                    "logs": [],
                    "result": {
                        "code": 0,
                        "message": "",
                        "driver_path": str(driver),
                        "browser_path": r"C:\Program Files\Microsoft\Edge\msedge.exe",
                    },
                }
            ).encode()
            completed = subprocess.CompletedProcess([], 0, payload, b"")

            with patch(
                "selenium.webdriver.common.selenium_manager.SeleniumManager._get_binary",
                return_value=manager,
            ), patch.object(
                browser_sniffer.subprocess,
                "run",
                return_value=completed,
            ) as run:
                resolved = resolve_windows_webdriver(
                    "edge",
                    r"C:\Program Files\Microsoft\Edge\msedge.exe",
                )

        self.assertEqual(resolved, str(driver))
        self.assertEqual(run.call_args.kwargs["stdin"], subprocess.DEVNULL)
        self.assertTrue(run.call_args.kwargs["capture_output"])
        self.assertEqual(run.call_args.kwargs["timeout"], 10)
        self.assertIn("--offline", run.call_args.args[0])
        self.assertIn("--avoid-browser-download", run.call_args.args[0])

    def test_windows_webdriver_manager_bounds_online_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            manager = Path(temp_dir) / "selenium-manager.exe"
            driver = Path(temp_dir) / "chromedriver.exe"
            manager.touch()
            driver.touch()
            missing = subprocess.CompletedProcess(
                [],
                0,
                json.dumps({"logs": [], "result": {"driver_path": ""}}).encode(),
                b"",
            )
            found = subprocess.CompletedProcess(
                [],
                0,
                json.dumps(
                    {"logs": [], "result": {"driver_path": str(driver)}}
                ).encode(),
                b"",
            )

            with patch(
                "selenium.webdriver.common.selenium_manager.SeleniumManager._get_binary",
                return_value=manager,
            ), patch.object(
                browser_sniffer.subprocess,
                "run",
                side_effect=[missing, found],
            ) as run:
                resolved = resolve_windows_webdriver(
                    "chrome",
                    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                )

        self.assertEqual(resolved, str(driver))
        self.assertEqual(run.call_count, 2)
        online_call = run.call_args_list[1]
        self.assertEqual(online_call.kwargs["timeout"], 30)
        self.assertNotIn("--offline", online_call.args[0])
        self.assertIn("--timeout", online_call.args[0])

    def test_windows_webdriver_manager_rejects_stale_cached_driver(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            manager = Path(temp_dir) / "selenium-manager.exe"
            driver = Path(temp_dir) / "chromedriver.exe"
            manager.touch()
            driver.touch()
            result = subprocess.CompletedProcess(
                [],
                0,
                json.dumps({"logs": [], "result": {"driver_path": str(driver)}}).encode(),
                b"",
            )

            with patch(
                "selenium.webdriver.common.selenium_manager.SeleniumManager._get_binary",
                return_value=manager,
            ), patch.object(
                browser_sniffer.subprocess,
                "run",
                side_effect=[result, result],
            ), patch.object(
                browser_sniffer,
                "_windows_file_major_version",
                side_effect=[154, 148, 154, 148],
            ):
                with self.assertRaisesRegex(RuntimeError, "不匹配"):
                    resolve_windows_webdriver(
                        "chrome",
                        r"C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
                    )

    def test_configure_chromium_audio_only_mutes_when_requested(self) -> None:
        class FakeOptions:
            def __init__(self) -> None:
                self.arguments: list[str] = []

            def add_argument(self, argument: str) -> None:
                self.arguments.append(argument)

        muted = FakeOptions()
        normal = FakeOptions()
        configure_chromium_audio(muted, mute_audio=True)
        configure_chromium_audio(normal, mute_audio=False)

        self.assertEqual(muted.arguments, ["--mute-audio"])
        self.assertEqual(normal.arguments, [])

    def test_task_ids_from_performance_logs_uses_latest_request(self) -> None:
        self.assertEqual(
            task_ids_from_performance_logs(
                [_performance_entry("old"), _performance_entry("day4-a,day4-b")]
            ),
            ["day4-a", "day4-b"],
        )

    def test_collect_task_groups_uses_each_clicked_tabs_request(self) -> None:
        class FakeElement:
            def __init__(self, driver, data_id, label, active, task_ids):
                self.driver = driver
                self.data_id = data_id
                self.text = label
                self.active = active
                self.task_ids = task_ids

            def is_displayed(self):
                return True

            def get_attribute(self, name):
                if name == "data-id":
                    return self.data_id
                if name == "data-activated":
                    return "true" if self.active else "false"
                return None

            def click(self):
                self.driver.logs.append(_performance_entry(self.task_ids))

        class FakeDriver:
            def __init__(self):
                self.logs = []
                self.elements = [
                    FakeElement(self, "day4", "DAY4", True, "day4-a,day4-b"),
                    FakeElement(self, "day5", "DAY5", False, "day5-a,day5-b,day5-c"),
                ]

            def find_elements(self, *_args):
                return self.elements

            def get_log(self, _name):
                entries = self.logs
                self.logs = []
                return entries

            def execute_script(self, *_args):
                return None

        self.assertEqual(
            collect_task_groups_from_tabs(FakeDriver(), timeout_per_tab=0.1),
            [
                {
                    "label": "DAY4",
                    "task_ids": ["day4-a", "day4-b"],
                    "active": True,
                },
                {
                    "label": "DAY5",
                    "task_ids": ["day5-a", "day5-b", "day5-c"],
                    "active": False,
                },
            ],
        )

    def test_normalize_tab_task_groups_requires_every_tab(self) -> None:
        payload = {
            "tab_count": 2,
            "groups": [
                {"label": "DAY4", "task_ids": ["a", "b"], "active": True},
                {"label": "DAY5", "task_ids": ["c", "c", "d"]},
            ],
        }
        self.assertEqual(
            normalize_tab_task_groups(payload),
            [
                {"label": "DAY4", "task_ids": ["a", "b"], "active": True},
                {"label": "DAY5", "task_ids": ["c", "d"], "active": False},
            ],
        )
        payload["tab_count"] = 3
        self.assertEqual(normalize_tab_task_groups(payload), [])

    def test_classify_sniff_payload(self) -> None:
        self.assertEqual(
            classify_sniff_payload({"type": "__bili_cookies__", "cookies": [1]}),
            ("cookies", [1]),
        )
        page_payload = {"type": "__bili_page__", "url": "u", "html": "h"}
        self.assertEqual(classify_sniff_payload(page_payload), ("page", page_payload))
        network_payload = {"url": "u", "data": {"code": 0}}
        self.assertEqual(
            classify_sniff_payload(network_payload),
            ("network", network_payload),
        )

    def test_select_login_cookies_requires_sessdata_and_dede_user_id(self) -> None:
        cookies = [
            {"name": "SESSDATA", "value": "sess"},
            {"name": "DedeUserID", "value": "1"},
            {"name": "bili_jct", "value": "csrf"},
            {"name": "unrelated", "value": "ignored"},
        ]

        filtered = select_login_cookies(cookies)
        self.assertIsNotNone(filtered)
        self.assertEqual(
            {cookie["name"] for cookie in filtered or []},
            {"SESSDATA", "DedeUserID", "bili_jct"},
        )
        self.assertIsNone(select_login_cookies(cookies[:1]))

    def test_is_sniff_finished_any_and_all_modes(self) -> None:
        self.assertFalse(is_sniff_finished([], finish_on_any=True))
        self.assertTrue(
            is_sniff_finished(
                [(True, False), (True, True), (False, False)],
                finish_on_any=True,
            )
        )
        self.assertFalse(
            is_sniff_finished(
                [(True, False), (True, True)],
                finish_on_any=False,
            )
        )
        self.assertTrue(
            is_sniff_finished(
                [(True, True), (True, True), (False, False)],
                finish_on_any=False,
            )
        )


class BrowserActionsTest(unittest.TestCase):
    class _ChromeSyncState:
        def __init__(self) -> None:
            self.request = ""
            self.result = None
            self.request_id = "a" * 32
            self.cookie = ""

        def begin_chrome_cookie_sync(self) -> str:
            self.request = self.request_id
            self.result = None
            return self.request_id

        def chrome_cookie_sync_request(self) -> str:
            return self.request

        def chrome_cookie_sync_result(self):
            return self.result

        def clear_chrome_cookie_sync(self, request_id: str | None = None) -> None:
            if request_id is None or request_id == self.request:
                self.request = ""
                self.result = None

        def saved_cookie(self) -> str:
            return self.cookie

        def sync(self) -> None:
            pass

    def _build_actions(self) -> tuple[BrowserActions, dict[str, list]]:
        events: dict[str, list] = {
            "warnings": [],
            "errors": [],
            "rooms": [],
            "cookies": [],
            "task_ids": [],
        }

        def post_ui_task(callback, *args, **kwargs) -> None:
            callback(*args, **kwargs)

        actions = BrowserActions(
            parent=None,
            show_warning=lambda title, msg: events["warnings"].append((title, msg)),
            show_error=lambda title, msg: events["errors"].append((title, msg)),
            post_ui_task=post_ui_task,
            set_room_id=events["rooms"].append,
            set_cookie=events["cookies"].append,
            set_task_ids=events["task_ids"].append,
            gui_state=self._ChromeSyncState(),
        )
        return actions, events

    def test_pick_browser_warns_when_none_available(self) -> None:
        actions, events = self._build_actions()

        with patch(
            "bilibili_drops_miner.gui_parts.browser_actions.available_browsers",
            return_value=[],
        ):
            self.assertIsNone(actions.pick_browser())

        self.assertEqual(
            events["warnings"],
            [("提示", "未检测到 Chrome 或 Edge，请先安装浏览器。")],
        )

    def test_apply_selected_task_group_applies_active_group(self) -> None:
        actions, events = self._build_actions()
        task_groups = [
            {"label": "昨天", "task_ids": ["old"]},
            {"label": "今天", "task_ids": ["task-a", "task-b"], "active": True},
        ]

        with patch(
            "bilibili_drops_miner.gui_parts.browser_actions.QInputDialog.getItem",
            return_value=("今天 (2 个任务)", True),
        ):
            actions.apply_selected_task_group(23612045, task_groups)

        self.assertEqual(events["rooms"], [23612045])
        self.assertEqual(events["task_ids"], ["task-a,task-b"])
        self.assertEqual(events["warnings"], [])

    def test_apply_single_task_group_without_prompt(self) -> None:
        actions, events = self._build_actions()

        with patch(
            "bilibili_drops_miner.gui_parts.browser_actions.QInputDialog.getItem"
        ) as get_item:
            actions.apply_selected_task_group(
                23612045,
                [{"label": "今天", "task_ids": ["task-a", "task-b"]}],
            )

        get_item.assert_not_called()
        self.assertEqual(events["task_ids"], ["task-a,task-b"])

    def test_browser_sniff_routes_error_to_ui_callback(self) -> None:
        actions, events = self._build_actions()

        def fake_start_browser_sniff(*_args, **kwargs) -> None:
            kwargs["on_error"]("错误", "浏览器启动失败")

        with patch(
            "bilibili_drops_miner.gui_parts.browser_actions.start_browser_sniff",
            side_effect=fake_start_browser_sniff,
        ):
            actions.browser_sniff(None, "hint")

        self.assertEqual(events["errors"], [("错误", "浏览器启动失败")])

    def test_browser_sniff_rejects_duplicate_background_task(self) -> None:
        actions, events = self._build_actions()

        class ActiveThread:
            @staticmethod
            def is_alive() -> bool:
                return True

        actions._browser_sniff_thread = ActiveThread()
        with patch(
            "bilibili_drops_miner.gui_parts.browser_actions.start_browser_sniff"
        ) as start:
            actions.browser_sniff(None, "hint", browser_preference="chrome")

        start.assert_not_called()
        self.assertEqual(events["warnings"][0][0], "浏览器正在启动")

    def test_auto_fetch_task_ids_handles_network_payload(self) -> None:
        actions, events = self._build_actions()

        with patch(
            "bilibili_drops_miner.gui_parts.browser_actions.QMessageBox.question",
            return_value=QMessageBox.Ok,
        ), patch.object(BrowserActions, "pick_browser", return_value="chrome"), patch.object(
            BrowserActions,
            "browser_sniff",
        ) as browser_sniff:
            actions.auto_fetch_task_ids(23612045)

        self.assertEqual(browser_sniff.call_args.kwargs["browser_preference"], "chrome")
        self.assertTrue(browser_sniff.call_args.kwargs["finish_on_any"])
        self.assertTrue(browser_sniff.call_args.kwargs["mute_audio"])
        self.assertEqual(
            browser_sniff.call_args.kwargs["initial_url"],
            "https://live.bilibili.com/23612045",
        )
        on_match = browser_sniff.call_args.kwargs["on_network_match"]
        on_match(
            {
                "page_url": "https://live.bilibili.com/23612045",
                "data": {
                    "code": 0,
                    "data": {"list": [{"task_id": "task-a"}, {"task_id": "task-b"}]},
                },
            }
        )

        self.assertEqual(events["rooms"], [23612045])
        self.assertEqual(events["task_ids"], ["task-a,task-b"])

    def test_static_discovery_does_not_launch_browser(self) -> None:
        actions, events = self._build_actions()

        class ImmediateThread:
            def __init__(self, *, target, **kwargs):
                self.target = target

            def start(self):
                self.target()

        groups = [{"label": "今天", "task_ids": ["a", "b"], "active": True}]
        with patch("bilibili_drops_miner.gui_parts.browser_actions.threading.Thread", ImmediateThread), patch(
            "bilibili_drops_miner.gui_parts.browser_actions.fetch_live_task_groups",
            return_value=groups,
        ) as fetch, patch.object(actions, "browser_sniff") as sniff:
            actions.auto_fetch_task_ids_mode1(23612045)
        fetch.assert_called_once_with(23612045)
        sniff.assert_not_called()
        self.assertEqual(events["task_ids"], ["a,b"])
        self.assertFalse(actions._task_discovery_pending)

    def test_static_discovery_handles_empty_error_and_duplicate(self) -> None:
        actions, events = self._build_actions()
        with patch("bilibili_drops_miner.gui_parts.browser_actions.threading.Thread") as thread, patch(
            "bilibili_drops_miner.gui_parts.browser_actions.fetch_live_task_groups",
            return_value=[],
        ) as fetch:
            actions.auto_fetch_task_ids_mode1(1)
            actions.auto_fetch_task_ids_mode1(1)
            thread.assert_called_once()
            thread.call_args.kwargs["target"]()
            self.assertFalse(actions._task_discovery_pending)
            fetch.side_effect = RuntimeError("sensitive response")
            actions.auto_fetch_task_ids_mode1(1)
            thread.call_args.kwargs["target"]()
        self.assertIn("浏览器获取", events["warnings"][-1][1])
        self.assertIn("浏览器获取", events["errors"][-1][1])
        self.assertNotIn("sensitive", events["errors"][-1][1])
        self.assertFalse(actions._task_discovery_pending)

    def test_browser_mode_parses_html_without_network_response(self) -> None:
        actions, events = self._build_actions()
        with patch("bilibili_drops_miner.gui_parts.browser_actions.QMessageBox.question", return_value=QMessageBox.Ok), patch.object(
            actions, "pick_browser", return_value="chrome"
        ), patch.object(actions, "browser_sniff") as sniff:
            actions.auto_fetch_task_ids_mode2(1)
        callback = sniff.call_args.kwargs["on_page_html"]
        with patch("bilibili_drops_miner.gui_parts.browser_actions.extract_bili_live_task_groups", return_value=[
            {"label": "今天", "task_ids": ["html-task"], "active": True}
        ]):
            self.assertTrue(callback("<html>", "https://live.bilibili.com/1"))
        self.assertEqual(events["task_ids"], ["html-task"])

    def test_auto_fetch_task_ids_handles_clicked_task_groups(self) -> None:
        actions, events = self._build_actions()

        with patch(
            "bilibili_drops_miner.gui_parts.browser_actions.QMessageBox.question",
            return_value=QMessageBox.Ok,
        ), patch.object(BrowserActions, "pick_browser", return_value="chrome"), patch.object(
            BrowserActions,
            "browser_sniff",
        ) as browser_sniff, patch(
            "bilibili_drops_miner.gui_parts.browser_actions.QInputDialog.getItem",
            return_value=("今天 (2 个任务)", True),
        ):
            actions.auto_fetch_task_ids(23612045)
            on_task_groups = browser_sniff.call_args.kwargs["on_task_groups"]
            self.assertTrue(
                on_task_groups(
                    [
                        {"label": "昨天", "task_ids": ["old-task"]},
                        {
                            "label": "今天",
                            "task_ids": ["today-a", "today-b"],
                            "active": True,
                        },
                    ],
                    "https://live.bilibili.com/23612045",
                )
            )

        self.assertEqual(events["rooms"], [23612045])
        self.assertEqual(events["task_ids"], ["today-a,today-b"])

    def test_auto_fetch_cookie_applies_filtered_cookie_string(self) -> None:
        actions, events = self._build_actions()

        with patch(
            "bilibili_drops_miner.gui_parts.browser_actions.chrome_companion_is_available",
            return_value=False,
        ), patch(
            "bilibili_drops_miner.gui_parts.browser_actions.QMessageBox.question",
            return_value=QMessageBox.Ok,
        ), patch.object(BrowserActions, "pick_browser", return_value="edge"), patch.object(
            BrowserActions,
            "browser_sniff",
        ) as browser_sniff:
            actions.auto_fetch_cookie()

        self.assertEqual(browser_sniff.call_args.kwargs["browser_preference"], "edge")
        on_cookies = browser_sniff.call_args.kwargs["on_cookies"]
        on_cookies(
            [
                {"name": "SESSDATA", "value": "sess"},
                {"name": "DedeUserID", "value": "1"},
            ]
        )

        self.assertEqual(events["cookies"], ["SESSDATA=sess; DedeUserID=1"])

    def test_auto_fetch_cookie_starts_correlated_current_chrome_sync(self) -> None:
        actions, _events = self._build_actions()

        with patch(
            "bilibili_drops_miner.gui_parts.browser_actions.chrome_companion_is_available",
            return_value=True,
        ), patch(
            "bilibili_drops_miner.gui_parts.browser_actions.ensure_native_messaging_host_registered",
            return_value=Path("host.json"),
        ) as ensure_host, patch(
            "bilibili_drops_miner.gui_parts.browser_actions.open_cookie_sync_page"
        ) as open_sync, patch.object(
            BrowserActions,
            "_auto_fetch_cookie_with_temporary_browser",
        ) as temporary_browser:
            actions.auto_fetch_cookie()

        ensure_host.assert_called_once_with()
        open_sync.assert_called_once_with("a" * 32)
        temporary_browser.assert_not_called()
        self.assertEqual(actions._chrome_sync_request_id, "a" * 32)

    def test_fetch_cookie_from_browser_applies_successful_extension_result(
        self,
    ) -> None:
        actions, events = self._build_actions()

        with patch(
            "bilibili_drops_miner.gui_parts.browser_actions.chrome_companion_is_available",
            return_value=True,
        ), patch(
            "bilibili_drops_miner.gui_parts.browser_actions.ensure_native_messaging_host_registered",
            return_value=Path("host.json"),
        ) as ensure_host, patch(
            "bilibili_drops_miner.gui_parts.browser_actions.open_cookie_sync_page"
        ) as open_sync:
            actions.fetch_cookie_from_browser()

        ensure_host.assert_called_once_with()
        open_sync.assert_called_once_with("a" * 32)
        self.assertEqual(events["warnings"], [])

        actions._gui_state.cookie = "SESSDATA=sess; DedeUserID=1"
        actions._gui_state.result = {
            "request_id": "a" * 32,
            "status": "success",
            "message": "done",
            "saved_count": 2,
        }
        actions._poll_chrome_cookie_sync()
        self.assertEqual(events["cookies"], ["SESSDATA=sess; DedeUserID=1"])
        self.assertIsNone(actions._chrome_sync_request_id)

    def test_fetch_cookie_from_browser_does_not_silently_fallback(self) -> None:
        actions, events = self._build_actions()

        with patch(
            "bilibili_drops_miner.gui_parts.browser_actions.chrome_companion_is_available",
            return_value=False,
        ), patch.object(
            BrowserActions,
            "_auto_fetch_cookie_with_temporary_browser",
        ) as temporary_browser:
            actions.fetch_cookie_from_browser()

        temporary_browser.assert_not_called()
        self.assertEqual(len(events["errors"]), 1)

    def test_fetch_cookie_from_browser_reports_logged_out_profile(self) -> None:
        actions, events = self._build_actions()

        with patch(
            "bilibili_drops_miner.gui_parts.browser_actions.chrome_companion_is_available",
            return_value=True,
        ), patch(
            "bilibili_drops_miner.gui_parts.browser_actions.ensure_native_messaging_host_registered",
            return_value=Path("host.json"),
        ), patch(
            "bilibili_drops_miner.gui_parts.browser_actions.open_cookie_sync_page"
        ):
            actions.fetch_cookie_from_browser()

        actions._gui_state.result = {
            "request_id": "a" * 32,
            "status": "error",
            "message": "当前 Chrome Profile 没有完整的 Bilibili 登录 Cookie",
            "saved_count": 0,
        }
        actions._poll_chrome_cookie_sync()
        self.assertEqual(len(events["warnings"]), 1)
        self.assertIn("已连接", events["warnings"][0][0])

    def test_fetch_cookie_from_browser_warns_after_sync_timeout(self) -> None:
        actions, events = self._build_actions()

        with patch(
            "bilibili_drops_miner.gui_parts.browser_actions.chrome_companion_is_available",
            return_value=True,
        ), patch(
            "bilibili_drops_miner.gui_parts.browser_actions.ensure_native_messaging_host_registered",
            return_value=Path("host.json"),
        ), patch(
            "bilibili_drops_miner.gui_parts.browser_actions.open_cookie_sync_page"
        ):
            actions.fetch_cookie_from_browser()

        actions._chrome_sync_deadline = 0
        actions._poll_chrome_cookie_sync()
        self.assertEqual(len(events["warnings"]), 1)
        self.assertIn("本机通信组件已注册", events["warnings"][0][1])


if __name__ == "__main__":
    unittest.main()
