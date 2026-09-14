from __future__ import annotations

import hmac
import json
import os
import re
import struct
import sys
from collections.abc import Sequence
from typing import Any, BinaryIO

from bilibili_drops_miner.gui_parts.chrome_companion import (
    CHROME_EXTENSION_ORIGIN,
)
from bilibili_drops_miner.gui_parts.gui_state import GuiStateStore
from bilibili_drops_miner.utils import join_cookie


MAX_NATIVE_MESSAGE_BYTES = 1024 * 1024
REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{16,128}$")
COOKIE_NAMES = {
    "SESSDATA",
    "bili_jct",
    "DedeUserID",
    "DedeUserID__ckMd5",
    "buvid3",
    "b_nut",
    "sid",
}


def is_native_messaging_invocation(argv: Sequence[str]) -> bool:
    """Return whether Chrome launched this executable as the native host.

    Chrome passes the extension origin as the first argument after the
    executable, followed by ``--parent-window=<handle>`` on Windows.  Looking
    at later arguments can accidentally route a normal GUI launch into the
    host if an unrelated argument happens to contain the origin.
    """
    if len(argv) < 2:
        return False
    first_argument = str(argv[1])
    if first_argument == "--native-messaging-host":
        return True
    return first_argument.rstrip("/") == CHROME_EXTENSION_ORIGIN.rstrip("/")


def set_native_messaging_binary_mode(stream: BinaryIO) -> None:
    """Set a Windows native-messaging stream to byte mode.

    The Windows C runtime otherwise translates ``\n`` to ``\r\n``.  That
    corrupts the length-prefixed JSON protocol documented by Chrome.
    """
    if sys.platform != "win32":
        return
    import msvcrt

    binary_mode = getattr(os, "O_BINARY", 0x8000)
    msvcrt.setmode(stream.fileno(), binary_mode)


def _standard_binary_stream(name: str, fd: int, mode: str) -> BinaryIO:
    stream = getattr(sys, name, None)
    binary_stream = getattr(stream, "buffer", None)
    if binary_stream is not None:
        return binary_stream

    # GUI-subsystem builds can expose sys.stdin/sys.stdout as None even though
    # Chrome inherited valid pipe handles. Re-wrap the descriptors without
    # taking ownership of them.
    return os.fdopen(fd, mode, buffering=0, closefd=False)


def _read_exact(stream: BinaryIO, size: int) -> bytes:
    chunks: list[bytes] = []
    remaining = size
    while remaining:
        chunk = stream.read(remaining)
        if not chunk:
            break
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def read_native_message(stream: BinaryIO) -> dict[str, Any]:
    header = _read_exact(stream, 4)
    if len(header) != 4:
        raise ValueError("native message header missing")
    (message_size,) = struct.unpack("=I", header)
    if message_size <= 0 or message_size > MAX_NATIVE_MESSAGE_BYTES:
        raise ValueError("native message size invalid")
    payload = _read_exact(stream, message_size)
    if len(payload) != message_size:
        raise ValueError("native message payload incomplete")
    message = json.loads(payload.decode("utf-8"))
    if not isinstance(message, dict):
        raise ValueError("native message must be an object")
    return message


def write_native_message(stream: BinaryIO, message: dict[str, Any]) -> None:
    payload = json.dumps(message, ensure_ascii=False).encode("utf-8")
    if len(payload) > MAX_NATIVE_MESSAGE_BYTES:
        raise ValueError("native response is too large")
    stream.write(struct.pack("=I", len(payload)))
    stream.write(payload)
    stream.flush()


def cookie_string_from_message(message: dict[str, Any]) -> tuple[str, list[str]]:
    if message.get("type") not in {
        "save_bilibili_cookies",
        "sync_bilibili_cookies",
    }:
        raise ValueError("unsupported native message")
    raw_cookies = message.get("cookies")
    if not isinstance(raw_cookies, list):
        raise ValueError("cookies must be a list")

    cookie_map: dict[str, str] = {}
    for raw_cookie in raw_cookies:
        if not isinstance(raw_cookie, dict):
            continue
        name = str(raw_cookie.get("name") or "").strip()
        value = str(raw_cookie.get("value") or "")
        if name in COOKIE_NAMES and value:
            cookie_map[name] = value

    if not cookie_map.get("SESSDATA") or not cookie_map.get("DedeUserID"):
        raise ValueError("当前 Chrome Profile 没有完整的 Bilibili 登录 Cookie")
    ordered_names = [name for name in COOKIE_NAMES if name in cookie_map]
    ordered_names.sort(key=lambda name: (name != "SESSDATA", name))
    ordered_map = {name: cookie_map[name] for name in ordered_names}
    return join_cookie(ordered_map), ordered_names


def sync_request_id_from_message(message: dict[str, Any]) -> str:
    raw_request_id = message.get("request_id")
    if not isinstance(raw_request_id, str):
        raise ValueError("Chrome Cookie 同步请求 ID 无效")
    request_id = raw_request_id.strip()
    if not REQUEST_ID_PATTERN.fullmatch(request_id):
        raise ValueError("Chrome Cookie 同步请求 ID 无效")
    return request_id


def handle_native_message(
    message: dict[str, Any],
    *,
    state: GuiStateStore | None = None,
) -> dict[str, Any]:
    store = state if state is not None else GuiStateStore()
    message_type = message.get("type")
    request_id: str | None = None
    if message_type == "sync_bilibili_cookies":
        request_id = sync_request_id_from_message(message)
        expected = store.chrome_cookie_sync_request()
        if not expected or not hmac.compare_digest(expected, request_id):
            raise ValueError("Chrome Cookie 同步请求已过期，请从应用中重新发起")

    try:
        cookie, cookie_names = cookie_string_from_message(message)
    except ValueError as exc:
        if request_id is not None:
            store.set_chrome_cookie_sync_result(
                request_id,
                status="error",
                message=str(exc),
            )
        raise

    store.set_saved_cookie(cookie)
    revision = store.mark_cookie_imported()
    if request_id is not None:
        store.set_chrome_cookie_sync_result(
            request_id,
            status="success",
            message="Cookie 已从当前 Chrome Profile 同步",
            saved_count=len(cookie_names),
        )
    store.sync()
    response: dict[str, Any] = {
        "ok": True,
        "saved_count": len(cookie_names),
        "cookie_names": cookie_names,
        "revision": revision,
    }
    if request_id is not None:
        response["request_id"] = request_id
    return response


def run_native_messaging_host(
    *,
    input_stream: BinaryIO | None = None,
    output_stream: BinaryIO | None = None,
    state: GuiStateStore | None = None,
) -> int:
    source = (
        input_stream
        if input_stream is not None
        else _standard_binary_stream("stdin", 0, "rb")
    )
    destination = (
        output_stream
        if output_stream is not None
        else _standard_binary_stream("stdout", 1, "wb")
    )
    # Only touch the process-owned standard streams.  Tests and embedders may
    # provide BytesIO objects that do not expose a Windows file descriptor.
    if input_stream is None:
        set_native_messaging_binary_mode(source)
    if output_stream is None:
        set_native_messaging_binary_mode(destination)
    try:
        message = read_native_message(source)
        response = handle_native_message(message, state=state)
    except Exception as exc:
        response = {"ok": False, "error": str(exc)}
    write_native_message(destination, response)
    return 0 if response.get("ok") else 1
