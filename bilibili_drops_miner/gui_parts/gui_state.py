from __future__ import annotations

import time
import json
import uuid
from pathlib import Path

from PySide6.QtCore import QByteArray, QSettings


SETTINGS_ORGANIZATION = "BiliBiliDropsMiner"
SETTINGS_APPLICATION = "BilibiliDropsMiner"

WINDOW_GEOMETRY_KEY = "main_window/geometry"
LAST_CONFIG_PATH_KEY = "config/last_path"
SAVED_COOKIE_KEY = "credentials/cookie"
COOKIE_IMPORT_REVISION_KEY = "credentials/cookie_import_revision"
CHROME_SYNC_REQUEST_KEY = "integration/chrome_sync_request"
CHROME_SYNC_RESULT_KEY = "integration/chrome_sync_result"


class GuiStateStore:
    """Persist local GUI state and the last explicitly entered session cookie."""

    def __init__(self, settings: QSettings | None = None) -> None:
        self._settings = (
            settings
            if settings is not None
            else QSettings(SETTINGS_ORGANIZATION, SETTINGS_APPLICATION)
        )

    def window_geometry(self) -> QByteArray:
        value = self._settings.value(WINDOW_GEOMETRY_KEY, QByteArray())
        if isinstance(value, QByteArray):
            return QByteArray(value)
        if isinstance(value, (bytes, bytearray)):
            return QByteArray(value)
        return QByteArray()

    def set_window_geometry(self, geometry: QByteArray) -> None:
        self._settings.setValue(WINDOW_GEOMETRY_KEY, geometry)

    def last_config_path(self) -> Path | None:
        value = self._settings.value(LAST_CONFIG_PATH_KEY, "")
        path_text = str(value or "").strip()
        if not path_text:
            return None
        return Path(path_text)

    def set_last_config_path(self, path: str | Path) -> None:
        normalized = Path(path).expanduser().resolve(strict=False)
        self._settings.setValue(LAST_CONFIG_PATH_KEY, str(normalized))

    def clear_last_config_path(self) -> None:
        self._settings.remove(LAST_CONFIG_PATH_KEY)

    def saved_cookie(self) -> str:
        return str(self._settings.value(SAVED_COOKIE_KEY, "") or "").strip()

    def set_saved_cookie(self, cookie: str) -> None:
        normalized = cookie.strip()
        if normalized:
            self._settings.setValue(SAVED_COOKIE_KEY, normalized)
        else:
            self.clear_saved_cookie()

    def clear_saved_cookie(self) -> None:
        self._settings.remove(SAVED_COOKIE_KEY)

    def cookie_import_revision(self) -> str:
        return str(self._settings.value(COOKIE_IMPORT_REVISION_KEY, "") or "")

    def mark_cookie_imported(self, revision: str | None = None) -> str:
        value = str(revision or time.time_ns())
        self._settings.setValue(COOKIE_IMPORT_REVISION_KEY, value)
        return value

    def begin_chrome_cookie_sync(self) -> str:
        """Create a request ID and discard the result from an earlier request."""
        request_id = uuid.uuid4().hex
        self._settings.setValue(CHROME_SYNC_REQUEST_KEY, request_id)
        self._settings.remove(CHROME_SYNC_RESULT_KEY)
        self._settings.sync()
        return request_id

    def chrome_cookie_sync_request(self) -> str:
        self._settings.sync()
        return str(self._settings.value(CHROME_SYNC_REQUEST_KEY, "") or "").strip()

    def chrome_cookie_sync_result(self) -> dict[str, object] | None:
        self._settings.sync()
        raw_value = str(self._settings.value(CHROME_SYNC_RESULT_KEY, "") or "").strip()
        if not raw_value:
            return None
        try:
            value = json.loads(raw_value)
        except (TypeError, ValueError):
            return None
        return value if isinstance(value, dict) else None

    def set_chrome_cookie_sync_result(
        self,
        request_id: str,
        *,
        status: str,
        message: str = "",
        saved_count: int = 0,
    ) -> dict[str, object]:
        normalized = str(request_id or "").strip()
        if not normalized:
            raise ValueError("Chrome Cookie 同步请求 ID 为空")
        if status not in {"success", "error"}:
            raise ValueError("Chrome Cookie 同步结果状态无效")
        result: dict[str, object] = {
            "request_id": normalized,
            "status": status,
            "message": str(message or ""),
            "saved_count": max(0, int(saved_count)),
        }
        self._settings.setValue(
            CHROME_SYNC_RESULT_KEY,
            json.dumps(result, ensure_ascii=False, separators=(",", ":")),
        )
        self._settings.sync()
        return result

    def clear_chrome_cookie_sync(self, request_id: str | None = None) -> None:
        """Remove one completed request without deleting a newer request."""
        current = self.chrome_cookie_sync_request()
        if request_id is not None and current != str(request_id).strip():
            return
        self._settings.remove(CHROME_SYNC_REQUEST_KEY)
        self._settings.remove(CHROME_SYNC_RESULT_KEY)
        self._settings.sync()

    def sync(self) -> None:
        self._settings.sync()
