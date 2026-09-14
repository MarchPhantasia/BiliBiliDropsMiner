from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import webbrowser
from pathlib import Path
from typing import Any
from urllib.parse import urlencode


CHROME_EXTENSION_ID = "illpcmbmojgliojnfhleklbdonlhmhfc"
CHROME_EXTENSION_ORIGIN = f"chrome-extension://{CHROME_EXTENSION_ID}/"
CHROME_COOKIE_SYNC_BASE_URL = "https://www.bilibili.com/"
CHROME_COOKIE_SYNC_FRAGMENT_KEY = "bdm_cookie_sync"
NATIVE_HOST_NAME = "com.mi0e.bilibili_drops_miner"
NATIVE_HOST_FILENAME = f"{NATIVE_HOST_NAME}.json"
WINDOWS_NATIVE_HOST_REGISTRY_PATH = (
    rf"Software\Google\Chrome\NativeMessagingHosts\{NATIVE_HOST_NAME}"
)
SUPPORTED_NATIVE_HOST_PLATFORMS = {"darwin", "win32"}
EXTENSION_ASSET_NAMES = (
    "manifest.json",
    "background.js",
    "content.js",
    "icon.png",
)
OBSOLETE_EXTENSION_ASSET_NAMES = ("sync.html", "sync.js", "sync.css")


def _is_packaged_runtime() -> bool:
    """Recognize PyInstaller and Nuitka standalone runtimes."""
    if bool(
        getattr(sys, "frozen", False)
        or getattr(sys.modules.get("__main__"), "__compiled__", None) is not None
        or globals().get("__compiled__") is not None
    ):
        return True
    executable_name = Path(sys.executable).name.casefold()
    return not executable_name.startswith(("python", "pythonw", "pypy"))


def chrome_extension_directory() -> Path:
    """Return the read-only extension assets shipped with this build."""
    if _is_packaged_runtime():
        bundle_root = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        return bundle_root / "chrome_extension"
    return Path(__file__).resolve().parents[2] / "chrome_extension"


def chrome_extension_install_directory(home: Path | None = None) -> Path:
    """Return a stable directory that is not removed by rebuilding the app."""
    user_home = home if home is not None else Path.home()
    if sys.platform == "win32":
        local_app_data = os.environ.get("LOCALAPPDATA") if home is None else None
        base = Path(local_app_data) if local_app_data else user_home / "AppData" / "Local"
    elif sys.platform == "darwin":
        base = user_home / "Library" / "Application Support"
    else:
        base = user_home / ".local" / "share"
    return base / "BiliBiliDropsMiner" / "ChromeExtension"


def install_chrome_extension_files(
    destination: str | Path | None = None,
) -> Path:
    """Copy the bundled extension to its stable, user-scoped install directory."""
    source = chrome_extension_directory()
    target = (
        Path(destination)
        if destination is not None
        else chrome_extension_install_directory()
    ).expanduser().resolve(strict=False)
    missing = [name for name in EXTENSION_ASSET_NAMES if not (source / name).is_file()]
    if missing:
        raise FileNotFoundError(
            f"Chrome 插件资源不完整：{', '.join(sorted(missing))}"
        )

    target.mkdir(parents=True, exist_ok=True)
    for name in EXTENSION_ASSET_NAMES:
        source_file = source / name
        target_file = target / name
        temporary = target_file.with_suffix(target_file.suffix + ".tmp")
        shutil.copyfile(source_file, temporary)
        os.replace(temporary, target_file)

    for name in OBSOLETE_EXTENSION_ASSET_NAMES:
        obsolete = target / name
        if obsolete.is_file():
            obsolete.unlink()
    return target


def chrome_native_host_manifest_path(home: Path | None = None) -> Path:
    user_home = home if home is not None else Path.home()
    if sys.platform == "win32":
        local_app_data = os.environ.get("LOCALAPPDATA") if home is None else None
        base = Path(local_app_data) if local_app_data else user_home / "AppData" / "Local"
        return base / "BiliBiliDropsMiner" / "NativeMessagingHosts" / NATIVE_HOST_FILENAME
    return (
        user_home
        / "Library"
        / "Application Support"
        / "Google"
        / "Chrome"
        / "NativeMessagingHosts"
        / NATIVE_HOST_FILENAME
    )


def native_host_executable_path() -> Path:
    """Return the packaged executable Chrome must start as the native host."""
    if not _is_packaged_runtime():
        raise RuntimeError(
            "源码运行不能注册 Native Messaging；请运行发行版 Bilibili Drops Miner.exe"
        )

    for candidate in (Path(sys.executable), Path(sys.argv[0])):
        resolved = candidate.resolve(strict=False)
        if not resolved.is_file():
            continue
        if resolved.name.casefold() in {"python.exe", "pythonw.exe"}:
            continue
        if sys.platform == "win32" and resolved.suffix.casefold() != ".exe":
            continue
        return resolved
    raise FileNotFoundError("找不到当前发行版 EXE，无法注册 Native Messaging")


def build_native_host_manifest(executable_path: str | Path) -> dict[str, Any]:
    executable = Path(executable_path).expanduser().resolve(strict=False)
    return {
        "name": NATIVE_HOST_NAME,
        "description": "Bilibili Drops Miner cookie bridge",
        "path": str(executable),
        "type": "stdio",
        "allowed_origins": [CHROME_EXTENSION_ORIGIN],
    }


def _windows_registry_views() -> list[tuple[str, int]]:
    import winreg

    views: list[tuple[str, int]] = []
    for label, attribute in (
        ("32-bit", "KEY_WOW64_32KEY"),
        ("64-bit", "KEY_WOW64_64KEY"),
    ):
        flag = int(getattr(winreg, attribute, 0))
        if all(existing_flag != flag for _, existing_flag in views):
            views.append((label, flag))
    return views


def _register_windows_native_host(manifest_path: Path) -> tuple[str, ...]:
    """Write and read back every available HKCU registry view Chrome checks."""
    import winreg

    written: list[str] = []
    errors: list[str] = []
    for label, view_flag in _windows_registry_views():
        try:
            access = int(getattr(winreg, "KEY_SET_VALUE", 0x0002)) | view_flag
            with winreg.CreateKeyEx(
                winreg.HKEY_CURRENT_USER,
                WINDOWS_NATIVE_HOST_REGISTRY_PATH,
                0,
                access,
            ) as key:
                winreg.SetValueEx(key, "", 0, winreg.REG_SZ, str(manifest_path))
                winreg.FlushKey(key)
            written.append(label)
        except OSError as exc:
            errors.append(f"{label}: {exc}")

    if not written:
        raise OSError("Native Messaging 注册表写入失败：" + "; ".join(errors))
    return tuple(written)


def _read_windows_native_host_registry() -> dict[str, str | None]:
    import winreg

    values: dict[str, str | None] = {}
    for label, view_flag in _windows_registry_views():
        try:
            access = int(getattr(winreg, "KEY_QUERY_VALUE", 0x0001)) | view_flag
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                WINDOWS_NATIVE_HOST_REGISTRY_PATH,
                0,
                access,
            ) as key:
                value, value_type = winreg.QueryValueEx(key, "")
            values[label] = str(value) if value_type == winreg.REG_SZ else None
        except OSError:
            values[label] = None
    return values


def verify_native_messaging_host_registration(
    manifest_path: str | Path | None = None,
    *,
    executable_path: str | Path | None = None,
) -> Path:
    """Fail with a precise error unless Chrome can discover this host."""
    destination = (
        Path(manifest_path)
        if manifest_path is not None
        else chrome_native_host_manifest_path()
    ).expanduser().resolve(strict=False)
    if not destination.is_file():
        raise FileNotFoundError(f"Native Messaging manifest 不存在：{destination}")

    try:
        payload = json.loads(destination.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError) as exc:
        raise ValueError(f"Native Messaging manifest 不是有效 JSON：{exc}") from exc

    expected_executable = (
        Path(executable_path).expanduser().resolve(strict=False)
        if executable_path is not None
        else native_host_executable_path()
    )
    actual_executable = Path(str(payload.get("path") or "")).resolve(strict=False)
    if actual_executable != expected_executable:
        raise ValueError(
            "Native Messaging manifest 指向了错误的程序："
            f"{actual_executable}（应为 {expected_executable}）"
        )
    if not actual_executable.is_file():
        raise FileNotFoundError(f"Native Messaging EXE 不存在：{actual_executable}")
    if payload.get("name") != NATIVE_HOST_NAME:
        raise ValueError("Native Messaging manifest 的 name 不匹配")
    if payload.get("type") != "stdio":
        raise ValueError("Native Messaging manifest 的 type 必须为 stdio")
    if payload.get("allowed_origins") != [CHROME_EXTENSION_ORIGIN]:
        raise ValueError("Native Messaging manifest 的 allowed_origins 不匹配")

    if sys.platform == "win32":
        values = _read_windows_native_host_registry()
        matching = [
            label
            for label, value in values.items()
            if value and Path(value).resolve(strict=False) == destination
        ]
        if not matching:
            details = ", ".join(
                f"{label}={value or '未注册'}" for label, value in values.items()
            )
            raise OSError(f"Chrome 注册表中找不到 Native Messaging host（{details}）")
    return destination


def register_native_messaging_host(
    *,
    executable_path: str | Path | None = None,
    manifest_path: str | Path | None = None,
) -> Path:
    uses_default_manifest_path = manifest_path is None
    executable = (
        native_host_executable_path()
        if executable_path is None
        else Path(executable_path).expanduser().resolve(strict=False)
    )
    destination = (
        Path(manifest_path)
        if manifest_path is not None
        else chrome_native_host_manifest_path()
    ).expanduser().resolve(strict=False)
    destination.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(
        build_native_host_manifest(executable),
        ensure_ascii=True,
        indent=2,
    )
    temporary = destination.with_suffix(destination.suffix + ".tmp")
    temporary.write_text(payload + "\n", encoding="utf-8")
    os.replace(temporary, destination)

    if sys.platform == "win32" and uses_default_manifest_path:
        _register_windows_native_host(destination)
        verify_native_messaging_host_registration(
            destination,
            executable_path=executable,
        )
    return destination


def ensure_native_messaging_host_registered() -> Path | None:
    """Self-heal and verify registration for the currently running build."""
    if not _is_packaged_runtime() or sys.platform not in SUPPORTED_NATIVE_HOST_PLATFORMS:
        return None
    return register_native_messaging_host()


def _open_chrome_url(url: str) -> None:
    if sys.platform == "darwin":
        command = ["open", "-a", "Google Chrome", url]
    elif sys.platform == "win32":
        from bilibili_drops_miner.gui_parts.browser_utils import find_browser_binary

        chrome_binary = find_browser_binary("chrome")
        if chrome_binary:
            command = [chrome_binary, url]
        else:
            startfile = getattr(os, "startfile", None)
            if startfile is not None:
                startfile(url)
            else:
                webbrowser.open(url)
            return
    else:
        command = ["xdg-open", url]
    # A Nuitka GUI process launched from Explorer has no usable console stdin.
    # Passing that invalid inherited handle to CreateProcess can fail with
    # ``[WinError 6] The handle is invalid`` before Chrome is started.
    subprocess.Popen(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def build_cookie_sync_url(request_id: str) -> str:
    normalized = str(request_id).strip()
    if not normalized:
        raise ValueError("Cookie 同步请求 ID 为空")
    fragment = urlencode({CHROME_COOKIE_SYNC_FRAGMENT_KEY: normalized})
    return f"{CHROME_COOKIE_SYNC_BASE_URL}#{fragment}"


def open_cookie_sync_page(request_id: str) -> None:
    _open_chrome_url(build_cookie_sync_url(request_id))


def open_extension_setup() -> Path:
    extension_dir = install_chrome_extension_files()
    _open_chrome_url("chrome://extensions/")
    return extension_dir


def chrome_companion_is_available() -> bool:
    """Return whether this runtime can attempt Chrome extension integration."""
    if not _is_packaged_runtime():
        return False
    if not chrome_extension_directory().joinpath("manifest.json").is_file():
        return False
    if sys.platform == "darwin":
        return Path("/Applications/Google Chrome.app").is_dir()
    if sys.platform == "win32":
        from bilibili_drops_miner.gui_parts.browser_utils import find_browser

        return find_browser("chrome")
    return False
