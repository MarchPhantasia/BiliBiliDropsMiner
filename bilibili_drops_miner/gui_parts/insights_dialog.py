from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QFileDialog, QMessageBox, QPlainTextEdit, QVBoxLayout

from bilibili_drops_miner.gui_parts.progress_insights import insight_details


class InsightsDialog(QDialog):
    def __init__(self, parent, snapshot, report) -> None:
        super().__init__(parent)
        self.setWindowTitle("进度哨兵 · 本次观察与诊断")
        self.resize(680, 440)
        self._snapshot = snapshot
        self._report = report
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        export = buttons.addButton("导出脱敏报告", QDialogButtonBox.ActionRole)
        export.setToolTip("只导出数值与状态，不含 Cookie、账号、房间/任务 ID、任务名称或日志")
        export.clicked.connect(self.export)
        layout = QVBoxLayout(self)
        layout.addWidget(self.text)
        layout.addWidget(buttons)
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.refresh()

    def refresh(self) -> None:
        text = insight_details(self._snapshot())
        if text != self.text.toPlainText():
            scroll = self.text.verticalScrollBar().value()
            self.text.setPlainText(text)
            self.text.verticalScrollBar().setValue(scroll)

    def export(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "导出脱敏诊断报告", "progress-report.json", "JSON (*.json)")
        if not path:
            return
        try:
            Path(path).write_text(json.dumps(self._report(), ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "导出失败", f"无法写入报告：{type(exc).__name__}")
