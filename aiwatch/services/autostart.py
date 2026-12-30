"""开机自启：HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run。

无需管理员权限；只写当前用户。失败不抛异常，返回 (ok, message)。
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

log = logging.getLogger(__name__)

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "AIWatch2"


def _command_for(exe: Path | None = None) -> str:
    if exe is not None:
        return f'"{exe}"'
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    script = Path(__file__).resolve().parents[2] / "run.pyw"
    return f'"{sys.executable}" "{script}"'


def _open_key(write: bool = False):
    import winreg

    if write:
        return winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE)
    return winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_QUERY_VALUE)


def is_enabled() -> bool:
    try:
        import winreg

        with _open_key() as key:
            winreg.QueryValueEx(key, VALUE_NAME)
        return True
    except FileNotFoundError:
        return False
    except OSError:
        return False


def enable(exe: Path | None = None) -> tuple[bool, str]:
    try:
        import winreg

        with _open_key(write=True) as key:
            winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, _command_for(exe))
        return True, "已设置为开机自启"
    except OSError as exc:
        log.warning("写入自启失败: %s", exc)
        return False, f"写入注册表失败: {exc}"


def disable() -> tuple[bool, str]:
    try:
        import winreg

        with _open_key(write=True) as key:
            winreg.DeleteValue(key, VALUE_NAME)
        return True, "已取消开机自启"
    except FileNotFoundError:
        return True, "本来就没有开机自启"
    except OSError as exc:
        log.warning("删除自启失败: %s", exc)
        return False, f"删除注册表失败: {exc}"


def apply(desired: bool, exe: Path | None = None) -> tuple[bool, str]:
    if desired == is_enabled() and desired:
        return True, "开机自启已启用"
    return enable(exe) if desired else disable()
