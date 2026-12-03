from __future__ import annotations

import json
import logging
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch
from urllib.parse import parse_qs

import httpx
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from bilibili_drops_miner import cli
from bilibili_drops_miner.client_parts.http import signed_request_json
from bilibili_drops_miner.gui_parts.gui_state import GuiStateStore
from bilibili_drops_miner.gui_parts.main_window import MinerGUI


NOTIFY_URL = "wxwork://corp/agent/secret/?to=user&tag=team&safe=1"


class NotificationIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_cli_preserves_notification_query(self):
        with patch.object(cli, "BilibiliWatchTimeMiner") as miner, patch.object(cli, "setup_logging"):
            result = cli.main(["--cookie", "synthetic", "--rooms", "123", "--notify-urls", NOTIFY_URL])
        self.assertEqual(result, 0)
        self.assertEqual(miner.call_args.args[0].notify_urls, [NOTIFY_URL])

    def test_gui_initial_and_live_config_preserve_notification_query(self):
        with tempfile.TemporaryDirectory() as directory:
            state = GuiStateStore(QSettings(str(Path(directory) / "gui.ini"), QSettings.IniFormat))
            with patch.object(MinerGUI, "_register_chrome_native_host"), patch.object(MinerGUI, "_check_update_silent"):
                window = MinerGUI(state)
            window.account_status_controller.close()
            try:
                window.cookie_edit.setText("synthetic")
                window.notify_urls_edit.setText(NOTIFY_URL)
                config = window._build_config()
                self.assertEqual(config.notify_urls, [NOTIFY_URL])
                controller = window.worker_controller
                controller.worker_thread = Mock()
                controller.worker_thread.is_alive.return_value = True
                controller.miner = Mock(config=config)
                updated = NOTIFY_URL + "&agent=2"
                window.notify_urls_edit.setText(updated)
                window._sync_config_to_miner()
                controller.miner.update_notifier.assert_called_once_with([updated])
                with patch("bilibili_drops_miner.gui_parts.main_window.show_about_dialog") as show:
                    window.show_about()
                self.assertEqual(show.call_args.kwargs["repository_url"],
                                 "https://github.com/MarchPhantasia/BiliBiliDropsMiner")
            finally:
                window.worker_controller.worker_thread = None
                window.worker_controller.miner = None
                window.close()


class UnifiedSignedRequestTests(unittest.IsolatedAsyncioTestCase):
    async def test_get_json_form_and_query_post_keep_wire_format(self):
        for method, kwargs in (
            ("GET", {}), ("POST", {}),
            ("POST", {"json": {"room_id": 123}}),
            ("POST", {"data": {"task_id": "task", "csrf": "synthetic"}}),
        ):
            with self.subTest(method=method, kwargs=kwargs):
                requests = []

                def respond(request):
                    requests.append(request)
                    return httpx.Response(200, json={"code": 0})

                sign = AsyncMock(return_value={"query": "preserved", "w_rid": "signature"})
                clear = Mock()
                async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
                    await signed_request_json(
                        http=client, sign_wbi=sign, clear_wbi_cache=clear,
                        logger=logging.getLogger(__name__), method=method,
                        url="https://example.invalid/api", params={"query": "preserved"},
                        headers={"X-Test": "yes"}, **kwargs,
                    )
                self.assertEqual(len(requests), 1)
                request = requests[0]
                self.assertEqual(request.method, method)
                self.assertEqual(request.url.params["w_rid"], "signature")
                self.assertEqual(request.headers["X-Test"], "yes")
                if "json" in kwargs:
                    self.assertEqual(json.loads(request.content), kwargs["json"])
                elif "data" in kwargs:
                    self.assertEqual(parse_qs(request.content.decode()),
                                     {key: [value] for key, value in kwargs["data"].items()})
                else:
                    self.assertEqual(request.content, b"")
                clear.assert_not_called()
