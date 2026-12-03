from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QLabel, QMainWindow, QPushButton

from bilibili_drops_miner.gui_parts.about_dialog import build_about_dialog
from bilibili_drops_miner.gui_parts.account_status import AccountStatus
from bilibili_drops_miner.gui_parts.gui_state import GuiStateStore
from bilibili_drops_miner.gui_parts.main_window import MinerGUI
from bilibili_drops_miner.miner import StopOutcome
from bilibili_drops_miner.gui_parts.main_layout import (
    MainWindowCallbacks,
    MainWindowWidgets,
    build_main_window_layout,
)


def _noop(*_args, **_kwargs) -> None:
    pass


class MainLayoutTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_build_main_window_layout_returns_expected_widgets(self) -> None:
        window = QMainWindow()
        callbacks = MainWindowCallbacks(
            auto_fetch_cookie=_noop,
            auto_fetch_room_id=_noop,
            auto_fetch_task_ids=_noop,
            start=_noop,
            stop=_noop,
            load_config=_noop,
            save_config=_noop,
            clear_logs=_noop,
            claim_rewards=_noop,
            refresh_tasks=_noop,
            toggle_log=_noop,
            fetch_cookie_from_browser=_noop,
            install_browser_extension=_noop,
            auto_fetch_task_ids_mode1=_noop,
            auto_fetch_task_ids_mode2=_noop,
            qr_login_cookie=_noop,
        )

        widgets = build_main_window_layout(window, callbacks)

        self.assertIsInstance(widgets, MainWindowWidgets)
        self.assertIsNotNone(window.centralWidget())
        self.assertEqual(
            widgets.cookie_edit.placeholderText(),
            "必填: SESSDATA=xxx; bili_jct=xxx; DedeUserID=xxx",
        )
        self.assertEqual(widgets.rooms_edit.placeholderText(), "必填: 直播间号，多个用逗号分隔")
        self.assertEqual(widgets.rooms_edit.text(), "23612045")
        self.assertEqual(
            widgets.task_ids_edit.placeholderText(),
            "可留空: 可用静态解析或浏览器嗅探自动获取",
        )
        self.assertEqual(
            widgets.notify_urls_edit.placeholderText(),
            "可留空: 通知 URL，如 gotify://host/token",
        )
        self.assertEqual(widgets.threads_edit.text(), "1")
        self.assertEqual(widgets.reconnect_edit.text(), "8")
        self.assertEqual(widgets.task_interval_edit.text(), "30")
        self.assertEqual(widgets.verbose_check.text(), "详细日志")
        self.assertEqual(widgets.disable_task_notify_check.text(), "禁用任务完成通知")
        self.assertFalse(widgets.progress_bar.isHidden())
        self.assertEqual(widgets.progress_bar.minimum(), 0)
        self.assertEqual(widgets.progress_bar.maximum(), 1)
        self.assertEqual(widgets.task_text.toPlainText(), "点击“手动刷新”查看任务进度")
        self.assertEqual(widgets.claim_rewards_btn.text(), "领取奖励")
        self.assertEqual(widgets.log_toggle_btn.text(), "▶ 运行日志")
        self.assertFalse(widgets.log_text.isVisible())
        self.assertTrue(widgets.start_btn.isEnabled())
        self.assertFalse(widgets.stop_btn.isEnabled())
        labels = {button.text() for button in window.findChildren(QPushButton)}
        self.assertIn("从浏览器获取 Cookie", labels)
        self.assertIn("安装 Chrome 插件", labels)
        self.assertIn("浏览器获取", labels)
        self.assertIn("扫码登录", labels)
        self.assertFalse(widgets.auto_claim_rewards_check.isChecked())
        self.assertEqual(widgets.account_status_label.text(), "账号：未填写 Cookie")
        self.assertIn("进度哨兵", widgets.progress_insights_label.text())

        window.close()

    def test_new_buttons_dispatch_to_independent_callbacks(self) -> None:
        callbacks = MainWindowCallbacks(**{
            name: Mock() for name in MainWindowCallbacks.__dataclass_fields__
        })
        window = QMainWindow()
        build_main_window_layout(window, callbacks)
        buttons = {button.text(): button for button in window.findChildren(QPushButton)}
        buttons["浏览器获取"].click()
        callbacks.auto_fetch_task_ids_mode2.assert_called_once()
        callbacks.auto_fetch_task_ids_mode1.assert_not_called()
        buttons["扫码登录"].click()
        callbacks.qr_login_cookie.assert_called_once()
        buttons["从浏览器获取 Cookie"].click()
        callbacks.fetch_cookie_from_browser.assert_called_once()
        buttons["安装 Chrome 插件"].click()
        callbacks.install_browser_extension.assert_called_once()
        buttons["进度诊断"].click()
        callbacks.show_progress_insights.assert_called_once()
        buttons["关于"].click()
        callbacks.show_about.assert_called_once()
        # Both room and task rows have an automatic button: only the task row
        # dispatches to the new static mode, not the compatibility browser API.
        for button in window.findChildren(QPushButton):
            if button.text() == "自动获取":
                button.click()
        callbacks.auto_fetch_room_id.assert_called_once()
        callbacks.auto_fetch_task_ids_mode1.assert_called_once()
        callbacks.auto_fetch_task_ids.assert_not_called()
        window.close()


class RunButtonStateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_buttons_follow_worker_lifecycle(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            state = GuiStateStore(
                QSettings(str(Path(temp_dir) / "gui.ini"), QSettings.IniFormat)
            )
            window = MinerGUI(gui_state=state)
            window.account_status_controller.close()
            try:
                window.cookie_edit.setText("cookie")
                window._on_account_status(AccountStatus("valid", "cookie", 42, "u"))
                thread = Mock()
                thread.is_alive.return_value = True
                controller = window.worker_controller

                def fake_start(_config, *, logger):
                    controller.worker_thread = thread
                    return True

                controller.start = fake_start

                def buttons() -> tuple[bool, bool]:
                    return window.start_btn.isEnabled(), window.stop_btn.isEnabled()

                self.assertEqual(buttons(), (True, False))
                window.start()
                self.assertEqual(buttons(), (False, True))
                window.stop()  # 停止中：仍只能停止（再点会升级为强制停止）
                self.assertEqual(buttons(), (False, True))
                thread.is_alive.return_value = False
                window._poll_worker_shutdown()
                self.assertEqual(buttons(), (True, False))

                # An exited owner does not mean all sessions are released.
                controller.worker_thread = thread
                controller.miner = Mock(login_invalidated=False)
                controller.miner.residual_session_count = 1
                controller.miner.poll_stop_state.return_value = StopOutcome.STOP_INCOMPLETE
                window._show_warning = Mock()
                window._poll_worker_shutdown()
                self.assertEqual(buttons(), (False, True))
                controller.miner.poll_stop_state.return_value = StopOutcome.STOPPED
                window._poll_worker_shutdown()
                self.assertEqual(buttons(), (True, False))
            finally:
                window.close()


class AboutDialogTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_buttons_open_repository_links(self) -> None:
        repo = "https://github.com/example/repo"
        dialog = build_about_dialog(
            None,
            app_version="1.2.3",
            update_channel="release",
            repository_url=repo,
            releases_url=repo + "/releases/latest",
        )
        labels = [label.text() for label in dialog.findChildren(QLabel)]
        self.assertIn("版本 1.2.3 · release\ngithub.com/example/repo", labels)
        opened = []
        with patch(
            "bilibili_drops_miner.gui_parts.about_dialog.webbrowser.open",
            side_effect=opened.append,
        ):
            for button in dialog.findChildren(QPushButton):
                button.click()
        self.assertEqual(
            sorted(opened),
            sorted([repo + "/issues", repo + "/releases/latest", repo]),
        )
        dialog.deleteLater()


if __name__ == "__main__":
    unittest.main()
