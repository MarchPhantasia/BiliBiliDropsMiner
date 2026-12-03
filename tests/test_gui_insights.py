from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication
from bilibili_drops_miner.client_parts.models import TaskProgress
from bilibili_drops_miner.gui_parts.gui_state import GuiStateStore
from bilibili_drops_miner.gui_parts.main_window import MinerGUI
from bilibili_drops_miner.gui_parts.insights_dialog import InsightsDialog


class GuiInsightsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        state = GuiStateStore(QSettings(str(Path(self.temp.name) / "state.ini"), QSettings.IniFormat))
        with patch.object(MinerGUI, "_register_chrome_native_host"), patch.object(MinerGUI, "_check_update_silent"):
            self.window = MinerGUI(state)
        self.window.account_status_controller.close()
        self.window.task_ids_edit.setText("task")
        self.window.worker_controller = Mock(is_running=True, stop_signal_set=False)
        self.window._reset_progress_insights()
        self.progress = [TaskProgress("task", "target", 1, 10, 60)]

    def tearDown(self):
        self.window._ui_alive = False
        self.window.deleteLater()
        self.app.sendPostedEvents()
        self.temp.cleanup()

    def test_old_result_cannot_cross_cookie_task_room_or_session_change(self):
        window = self.window
        for editor, value in [(window.cookie_edit, "secret"), (window.task_ids_edit, "other"), (window.rooms_edit, "2")]:
            token = window._insight_generation
            editor.setText(value)
            window._observe_task_progress(token, self.progress)
            self.assertEqual(window.progress_insights.snapshot()["successful_refreshes"], 0)
        token = window._insight_generation
        window._stop_progress_insights()
        window._reset_progress_insights()
        window._observe_task_progress(token, self.progress)
        self.assertEqual(window.progress_insights.snapshot()["successful_refreshes"], 0)

    def test_current_result_visible_stop_freezes_and_no_extra_requests(self):
        window = self.window
        window.task_controller.refresh = Mock()
        token = window._insight_generation
        window._observe_task_progress(token, self.progress)
        self.assertEqual(window.progress_insights.snapshot()["successful_refreshes"], 1)
        window._render_progress_insights()
        window.task_controller.refresh.assert_not_called()
        window._stop_progress_insights()
        window._observe_task_progress(token, None)
        self.assertIn("已停止", window.progress_insights_label.text())
        self.assertEqual(window.progress_insights.snapshot()["failed_refreshes"], 0)

    def test_empty_targets_and_long_warning_fit_small_window(self):
        window = self.window
        window.task_ids_edit.clear()
        self.assertEqual(window._insight_snapshot()["state"], "no_targets")
        window.task_ids_edit.setText("task")
        window._observe_task_progress(window._insight_generation, None)
        window.resize(940, 760)
        window.show()
        self.app.processEvents()
        self.assertLessEqual(window.minimumSizeHint().width(), 940)
        self.assertLessEqual(window.minimumSizeHint().height(), 760)
        window.hide()

    def test_dialog_exports_only_sanitized_report(self):
        window = self.window
        self.progress[0].task_name = "SESSDATA=private"
        window._observe_task_progress(window._insight_generation, self.progress)
        dialog = InsightsDialog(window, window.progress_insights.snapshot, window.progress_insights.export_report)
        path = Path(self.temp.name) / "report.json"
        with patch("bilibili_drops_miner.gui_parts.insights_dialog.QFileDialog.getSaveFileName", return_value=(str(path), "JSON")):
            dialog.export()
        report = path.read_text(encoding="utf-8")
        self.assertNotIn("private", report)
        self.assertEqual(json.loads(report)["rows"][0]["current"], 10)
        self.assertIn("本观察段", dialog.text.toPlainText())
        dialog.timer.stop()
        dialog.deleteLater()


if __name__ == "__main__":
    unittest.main()
