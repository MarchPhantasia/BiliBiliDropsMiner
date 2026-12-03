from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QInputDialog, QMessageBox, QWidget

from bilibili_drops_miner.client_parts.task_discovery import fetch_live_task_groups
from bilibili_drops_miner.gui_parts.browser_sniffer import start_browser_sniff
from bilibili_drops_miner.gui_parts.browser_progress import BrowserPreparationDialog
from bilibili_drops_miner.gui_parts.chrome_companion import (
    chrome_companion_is_available,
    ensure_native_messaging_host_registered,
    open_cookie_sync_page,
    open_extension_setup,
)
from bilibili_drops_miner.gui_parts.gui_state import GuiStateStore
from bilibili_drops_miner.utils import extract_bili_live_task_groups
from bilibili_drops_miner.gui_parts.browser_utils import (
    available_browsers,
    browser_label,
    detect_default_browser,
    extract_room_id_from_live_url,
)


class BrowserActions:
    CHROME_SYNC_POLL_INTERVAL_MS = 100
    CHROME_SYNC_TIMEOUT_SECONDS = 10.0

    def __init__(
        self,
        *,
        parent: QWidget | None,
        show_warning: Callable[[str, str], None],
        show_error: Callable[[str, str], None],
        post_ui_task: Callable[..., None],
        set_room_id: Callable[[int], None],
        set_cookie: Callable[[str], None],
        set_task_ids: Callable[[str], None],
        logger: logging.Logger | None = None,
        gui_state: GuiStateStore | None = None,
    ) -> None:
        self._parent = parent
        self._show_warning = show_warning
        self._show_error = show_error
        self._post_ui_task = post_ui_task
        self._set_room_id = set_room_id
        self._set_cookie = set_cookie
        self._set_task_ids = set_task_ids
        self._logger = logger or logging.getLogger(__name__)
        self._gui_state = gui_state if gui_state is not None else GuiStateStore()
        self._chrome_sync_timer = QTimer(parent)
        self._chrome_sync_timer.setInterval(self.CHROME_SYNC_POLL_INTERVAL_MS)
        self._chrome_sync_timer.timeout.connect(self._poll_chrome_cookie_sync)
        self._chrome_sync_request_id: str | None = None
        self._chrome_sync_deadline = 0.0
        self._browser_sniff_thread: Any | None = None
        self._task_discovery_lock = threading.Lock()
        self._task_discovery_pending = False
        self._browser_cancel: threading.Event | None = None
        self._preparation_dialog: BrowserPreparationDialog | None = None

    def pick_browser(self) -> str | None:
        available = available_browsers()
        if not available:
            self._show_warning("提示", "未检测到 Chrome 或 Edge，请先安装浏览器。")
            return None
        if len(available) == 1:
            return available[0]

        default = detect_default_browser()
        if default not in available:
            default = available[0]

        msg = QMessageBox(self._parent)
        msg.setIcon(QMessageBox.Question)
        msg.setWindowTitle("选择浏览器")
        msg.setText(
            f"检测到系统默认浏览器为 {browser_label(default)}。\n"
            "请选择用于自动获取的浏览器："
        )

        default_btn = msg.addButton(
            f"默认 ({browser_label(default)})",
            QMessageBox.AcceptRole,
        )
        other_buttons: dict[object, str] = {}
        for browser in available:
            if browser == default:
                continue
            button = msg.addButton(
                browser_label(browser),
                QMessageBox.ActionRole,
            )
            other_buttons[button] = browser
        cancel_btn = msg.addButton("取消", QMessageBox.RejectRole)

        msg.exec()
        clicked = msg.clickedButton()
        if clicked is None or clicked == cancel_btn:
            return None
        if clicked == default_btn:
            return default
        return other_buttons.get(clicked, default)

    def apply_selected_task_group(
        self,
        room_id: int | None,
        task_groups: list[dict[str, object]],
    ) -> None:
        if room_id is not None and room_id > 0:
            self._set_room_id(room_id)

        if not task_groups:
            self._show_warning("提示", "未从当前直播页解析到掉宝任务分组")
            return

        default_index = 0
        for index, group in enumerate(task_groups):
            if bool(group.get("active")):
                default_index = index
                break

        selected_index = default_index
        if len(task_groups) > 1:
            options = [
                f"{str(group.get('label') or '任务组')} ({len(group.get('task_ids') or [])} 个任务)"
                for group in task_groups
            ]
            selected_option, ok = QInputDialog.getItem(
                self._parent,
                "选择掉宝任务组",
                "检测到多个按日期分组的掉宝任务，请选择要填入的一组：",
                options,
                default_index,
                False,
            )
            if not ok:
                self._logger.info("用户取消了掉宝任务组选择")
                return

            try:
                selected_index = options.index(selected_option)
            except ValueError:
                selected_index = default_index

        selected_group = task_groups[selected_index]
        task_ids = [
            str(task_id).strip()
            for task_id in (selected_group.get("task_ids") or [])
            if str(task_id).strip()
        ]
        if not task_ids:
            self._show_warning("提示", "所选分组中没有可用的任务 ID")
            return

        self._set_task_ids(",".join(task_ids))
        self._logger.info(
            "任务ID获取成功: %s -> %s",
            selected_group.get("label") or f"任务组 {selected_index + 1}",
            ",".join(task_ids),
        )

    def browser_sniff(
        self,
        url_keyword: str | None,
        hint: str,
        on_network_match: Callable[[Any], None] | None = None,
        on_cookies: Callable[[list[dict[str, Any]]], None] | None = None,
        on_page_url: Callable[[int], None] | None = None,
        on_page_html: Callable[[str, str], bool] | None = None,
        on_page_state: Callable[[dict[str, Any], str], bool] | None = None,
        on_task_groups: Callable[[list[dict[str, object]], str], bool] | None = None,
        browser_preference: str | None = None,
        finish_on_any: bool = False,
        initial_url: str = "https://www.bilibili.com/",
        mute_audio: bool = False,
    ) -> None:
        if self._browser_cancel is not None:
            if self._preparation_dialog is not None or self._browser_cancel.is_set():
                self._show_warning("提示", "自动获取正在执行，请等待本次操作结束。")
                return
            # 浏览器已打开后进度对话框（唯一的取消入口）已关闭，而嗅探循环
            # 最长还会等 2 分钟；不给出口的话用户只能干等。
            answer = QMessageBox.question(
                self._parent,
                "自动获取正在执行",
                "上一次自动获取仍在等待浏览器中的操作。<br><br>"
                "是否结束上一次自动获取？结束后请稍候几秒再重试。",
                QMessageBox.Yes | QMessageBox.No,
            )
            if answer == QMessageBox.Yes and self._browser_cancel is not None:
                self._browser_cancel.set()
            return
        cancel = threading.Event()
        self._browser_cancel = cancel
        dialog = BrowserPreparationDialog(self._parent)
        self._preparation_dialog = dialog
        dialog.canceled.connect(cancel.set)
        dialog.show()

        def status(message: str) -> None:
            self._post_ui_task(update_status, message)

        def update_status(message: str) -> None:
            if self._preparation_dialog is dialog and not cancel.is_set():
                dialog.set_status(message)

        def ready() -> None:
            if self._preparation_dialog is dialog:
                self._preparation_dialog = None
                dialog.finish()

        def finished() -> None:
            ready()
            if self._browser_cancel is cancel:
                self._browser_cancel = None

        def on_error(title: str, message: str) -> None:
            def show_error() -> None:
                ready()
                if not cancel.is_set():
                    self._show_error(title, message)
            self._post_ui_task(show_error)

        try:
            self._browser_sniff_thread = start_browser_sniff(
                url_keyword,
                hint,
                on_error=on_error,
                on_network_match=on_network_match,
                on_cookies=on_cookies,
                on_page_url=on_page_url,
                on_page_html=on_page_html,
                browser_preference=browser_preference,
                finish_on_any=finish_on_any,
                initial_url=initial_url,
                mute_audio=mute_audio,
                on_page_state=on_page_state,
                on_task_groups=on_task_groups,
                logger=self._logger,
                on_preparation_status=status,
                on_browser_ready=lambda: self._post_ui_task(ready),
                on_finished=lambda: self._post_ui_task(finished),
                cancel_event=cancel,
            )
        except Exception:
            finished()
            raise

    def close(self) -> None:
        self._chrome_sync_timer.stop()
        self._chrome_sync_request_id = None
        if self._browser_cancel is not None:
            self._browser_cancel.set()
        if self._preparation_dialog is not None:
            self._preparation_dialog.finish()
            self._preparation_dialog = None

    def auto_fetch_room_id(self) -> None:
        ok = QMessageBox.question(
            self._parent,
            "无需登录，自动获取房间号",
            "支持 Chrome / Edge，将优先使用系统默认浏览器。<br><br>"
            "点击确定后选择浏览器，并在 2 分钟内进入目标直播间，<br>"
            "即可自动获取房间号。<br><br>"
            "捕获成功后浏览器会自动关闭。",
            QMessageBox.Ok | QMessageBox.Cancel,
        )
        if ok != QMessageBox.Ok:
            return

        browser = self.pick_browser()
        if browser is None:
            return

        def on_room(room_id: int) -> None:
            self._post_ui_task(self._set_room_id, room_id)
            self._logger.info("房间号获取成功: %s", room_id)

        self.browser_sniff(
            None,
            "已打开浏览器，请进入目标直播间",
            on_page_url=on_room,
            browser_preference=browser,
        )

    def auto_fetch_task_ids_mode1(self, room_id: int) -> None:
        """Fetch task IDs directly from the live-room HTML."""
        with self._task_discovery_lock:
            if self._task_discovery_pending:
                self._post_ui_task(
                    self._show_warning,
                    "提示",
                    "自动获取任务 ID 正在执行，请稍候。",
                )
                return
            self._task_discovery_pending = True

        def worker() -> None:
            try:
                task_groups = fetch_live_task_groups(room_id)
                if not task_groups:
                    self._post_ui_task(
                        self._show_warning,
                        "提示",
                        "静态页面未解析到任务 ID，请使用“浏览器获取”。",
                    )
                    return
                self._post_ui_task(
                    self.apply_selected_task_group,
                    room_id,
                    task_groups,
                )
            except Exception as exc:
                self._logger.warning(
                    "静态获取任务 ID 失败: %s",
                    type(exc).__name__,
                )
                self._post_ui_task(
                    self._show_error,
                    "错误",
                    "静态获取任务 ID 失败，请使用“浏览器获取”重试。",
                )
            finally:
                with self._task_discovery_lock:
                    self._task_discovery_pending = False

        threading.Thread(
            target=worker,
            name="task-id-static-discovery",
            daemon=True,
        ).start()

    def auto_fetch_task_ids_mode2(self, room_id: int) -> None:
        ok = QMessageBox.question(
            self._parent,
            "无需登录，自动获取任务ID",
            "支持 Chrome / Edge，将优先使用系统默认浏览器。<br><br>"
            f"点击确定后将打开直播间 {room_id}，自动获取任务 ID。<br><br>"
            "若检测到多个任务组，将提示选择要使用的一组。<br><br>"
            "捕获成功后浏览器会自动关闭。",
            QMessageBox.Ok | QMessageBox.Cancel,
        )
        if ok != QMessageBox.Ok:
            return

        browser = self.pick_browser()
        if browser is None:
            return

        def on_task_groups(
            task_groups: list[dict[str, object]], page_url: str
        ) -> bool:
            room_id = extract_room_id_from_live_url(page_url)
            if not task_groups:
                return False
            self._post_ui_task(self.apply_selected_task_group, room_id, task_groups)
            return True

        def on_page_html(page_html: str, page_url: str) -> bool:
            groups = extract_bili_live_task_groups(page_html)
            return on_task_groups(groups, page_url)

        def on_match(payload: Any) -> None:
            payload_data = payload if isinstance(payload, dict) else {}
            request_url = str(payload_data.get("url") or "")
            page_url = str(payload_data.get("page_url") or "")
            room_id = extract_room_id_from_live_url(page_url)
            if room_id is None:
                room_id = extract_room_id_from_live_url(request_url)
            if room_id is not None:
                self._post_ui_task(self._set_room_id, room_id)
                self._logger.info("房间号获取成功: %s", room_id)

            data = payload_data.get("data")
            if not isinstance(data, dict):
                raise ValueError("task response payload invalid")
            if data.get("code") != 0:
                raise ValueError("response code != 0")
            tasks = data.get("data", {}).get("list", [])
            task_ids = [task.get("task_id") for task in tasks if task.get("task_id")]
            if not task_ids:
                raise ValueError("empty task list")
            self._post_ui_task(self._set_task_ids, ",".join(task_ids))
            self._logger.info(
                "任务ID获取成功（API 兜底）: %s",
                ",".join(task_ids),
            )

        self.browser_sniff(
            "/x/task/totalv2",
            f"已打开直播间 {room_id}，正在获取任务 ID",
            on_network_match=on_match,
            on_page_html=on_page_html,
            on_task_groups=on_task_groups,
            browser_preference=browser,
            finish_on_any=True,
            initial_url=f"https://live.bilibili.com/{room_id}",
            mute_audio=True,
        )

    def auto_fetch_task_ids(self, room_id: int) -> None:
        """Backward-compatible alias for browser-based task discovery."""
        self.auto_fetch_task_ids_mode2(room_id)

    def _auto_fetch_cookie_with_temporary_browser(self) -> None:
        ok = QMessageBox.question(
            self._parent,
            "自动获取Cookie",
            "支持 Chrome / Edge，将优先使用系统默认浏览器。<br><br>"
            "点击确定后选择浏览器，并在 2 分钟内登录 B 站，<br>"
            "进入任意页面后即可自动获取 Cookie。<br><br>"
            "捕获成功后浏览器会自动关闭。",
            QMessageBox.Ok | QMessageBox.Cancel,
        )
        if ok != QMessageBox.Ok:
            return

        browser = self.pick_browser()
        if browser is None:
            return

        def on_cookies(cookies: list[dict[str, Any]]) -> None:
            cookie_str = "; ".join(
                f"{cookie['name']}={cookie['value']}"
                for cookie in cookies
                if cookie.get("name")
            )
            if not cookie_str:
                self._post_ui_task(
                    self._show_warning,
                    "提示",
                    "未获取到 Cookie，请确认已登录 B 站",
                )
                return
            self._post_ui_task(self._set_cookie, cookie_str)
            self._logger.info("Cookie 获取成功")

        self.browser_sniff(
            None,
            "已打开浏览器，正在获取 Cookie…",
            on_cookies=on_cookies,
            browser_preference=browser,
        )

    def _clear_chrome_cookie_sync(self) -> None:
        request_id = self._chrome_sync_request_id
        self._chrome_sync_timer.stop()
        if request_id:
            try:
                self._gui_state.clear_chrome_cookie_sync(request_id)
            except Exception:
                self._logger.exception("清理 Chrome Cookie 同步状态失败")
        self._chrome_sync_request_id = None
        self._chrome_sync_deadline = 0.0

    def _poll_chrome_cookie_sync(self) -> None:
        request_id = self._chrome_sync_request_id
        if not request_id:
            self._chrome_sync_timer.stop()
            return

        try:
            self._gui_state.sync()
            result = self._gui_state.chrome_cookie_sync_result()
        except Exception:
            self._logger.exception("读取 Chrome Cookie 同步结果失败")
            result = None

        if result and result.get("request_id") == request_id:
            status = result.get("status")
            message = str(result.get("message") or "")
            saved_count = int(result.get("saved_count") or 0)
            if status == "success":
                cookie = self._gui_state.saved_cookie()
                if cookie:
                    self._set_cookie(cookie)
                self._logger.info(
                    "Chrome 插件连接成功，已同步 %d 项 Cookie",
                    saved_count,
                )
            else:
                self._show_warning(
                    "Chrome 插件已连接，但 Cookie 获取失败",
                    message or "当前 Chrome Profile 没有可用的 Bilibili 登录 Cookie。",
                )
            self._clear_chrome_cookie_sync()
            return

        if time.monotonic() < self._chrome_sync_deadline:
            return

        self._clear_chrome_cookie_sync()
        self._logger.warning(
            "在 %.1f 秒内未收到 Chrome 插件的 Cookie 同步请求",
            self.CHROME_SYNC_TIMEOUT_SECONDS,
        )
        self._show_warning(
            "Chrome 插件没有响应",
            "本机通信组件已注册并通过检查，但当前 Chrome Profile 没有执行同步请求。\n\n"
            "请点击“安装 Chrome 插件”，删除旧的 1.0.0 版本，然后从已复制的固定目录"
            "重新加载 2.0.0 版本；并确认插件处于启用状态。",
        )

    def _sync_cookie_from_current_chrome(self) -> bool:
        """Open a normal Bilibili page and wait for one correlated sync result."""
        self._clear_chrome_cookie_sync()
        try:
            manifest_path = ensure_native_messaging_host_registered()
        except Exception as exc:
            raise RuntimeError(f"Native Messaging 注册检查失败：{exc}") from exc
        if manifest_path is None:
            raise RuntimeError("请使用打包后的发行版 EXE 获取当前 Chrome Cookie")

        request_id = self._gui_state.begin_chrome_cookie_sync()
        self._chrome_sync_request_id = request_id
        self._chrome_sync_deadline = (
            time.monotonic() + self.CHROME_SYNC_TIMEOUT_SECONDS
        )
        try:
            open_cookie_sync_page(request_id)
        except Exception as exc:
            self._clear_chrome_cookie_sync()
            raise RuntimeError(f"打开 Chrome 失败：{exc}") from exc

        self._chrome_sync_timer.start()
        self._logger.info(
            "Native Messaging 已验证，正在等待当前 Chrome Profile 同步 Cookie"
        )
        return True

    def install_browser_extension(self) -> None:
        try:
            manifest_path = ensure_native_messaging_host_registered()
            if manifest_path is None:
                raise RuntimeError("请使用打包后的发行版 EXE 安装配套插件")
            extension_dir = open_extension_setup()
            clipboard = QGuiApplication.clipboard()
            if clipboard is not None:
                clipboard.setText(str(extension_dir))
        except Exception as exc:
            self._logger.exception("准备 Chrome 插件失败")
            self._show_error(
                "Chrome 插件准备失败",
                f"本机通信组件或插件文件准备失败：\n{exc}",
            )
            return

        QMessageBox.information(
            self._parent,
            "安装或修复 Chrome 插件",
            "Chrome 扩展管理页已打开，固定插件目录也已复制到剪贴板。\n\n"
            "请先删除旧的“Bilibili Drops Miner Cookie Bridge”，开启开发者模式，"
            "点击“加载已解压的扩展程序”，在目录选择框中粘贴：\n"
            f"{extension_dir}\n\n"
            "确认版本为 2.0.0 后，再点击“从浏览器获取 Cookie”。\n\n"
            f"本机通信组件已注册并验证：\n{manifest_path}",
        )

    def fetch_cookie_from_browser(self) -> None:
        if not chrome_companion_is_available():
            self._show_error(
                "当前环境不支持 Chrome 插件同步",
                "请使用包含 chrome_extension 的 Windows/macOS 发行版，并确认已安装 Google Chrome。",
            )
            return

        try:
            self._sync_cookie_from_current_chrome()
        except Exception as exc:
            self._logger.exception("Chrome Cookie 同步启动失败")
            self._show_error(
                "Chrome Cookie 同步启动失败",
                str(exc),
            )

    def auto_fetch_cookie(self) -> None:
        if chrome_companion_is_available():
            self.fetch_cookie_from_browser()
        else:
            self._auto_fetch_cookie_with_temporary_browser()
