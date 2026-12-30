"""全局热键：默认 Ctrl+Alt+F9（AI 完成 -> 我需要回到工作）。

用 user32.RegisterHotKey + 独立线程消息循环。注册失败（被占用）不抛异常，
返回原因给界面提示；线程退出通过 PostThreadMessage(WM_QUIT)。
"""

from __future__ import annotations

import ctypes
import logging
import threading
from ctypes import wintypes
from typing import Callable

log = logging.getLogger(__name__)

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
PM_REMOVE = 0x0001

VK = {
    "F1": 0x70, "F2": 0x71, "F3": 0x72, "F4": 0x73, "F5": 0x74, "F6": 0x75,
    "F7": 0x76, "F8": 0x77, "F9": 0x78, "F10": 0x79, "F11": 0x7A, "F12": 0x7B,
    "SPACE": 0x20, "TAB": 0x09, "ENTER": 0x0D, "ESC": 0x1B, "ESC.": 0x1B,
}


def parse_hotkey(text: str) -> tuple[int, int] | None:
    """把 "Ctrl+Alt+F9" 解析成 (modifiers, vk)；解析失败返回 None。"""
    if not text or not text.strip():
        return None
    mods = 0
    key = ""
    for part in text.split("+"):
        token = part.strip().upper()
        if token in ("CTRL", "CONTROL"):
            mods |= MOD_CONTROL
        elif token == "ALT":
            mods |= MOD_ALT
        elif token == "SHIFT":
            mods |= MOD_SHIFT
        elif token in ("WIN", "WINDOWS"):
            mods |= MOD_WIN
        else:
            key = token
    if not key or mods == 0:
        return None
    vk = VK.get(key)
    if vk is None and len(key) == 1 and key.isalnum():
        vk = ord(key)
    if vk is None:
        return None
    return mods, vk


class Hotkey:
    HOTKEY_ID = 0xA1

    def __init__(self, text: str, callback: Callable[[], None]) -> None:
        self.text = text
        self.callback = callback
        self._thread: threading.Thread | None = None
        self._tid: int | None = None
        self._ready = threading.Event()
        self.ok = False
        self.error = ""

    def start(self) -> bool:
        parsed = parse_hotkey(self.text)
        if parsed is None:
            self.error = f"无法解析快捷键: {self.text!r}"
            return False
        mods, vk = parsed
        self._thread = threading.Thread(target=self._loop, args=(mods, vk), name="Hotkey", daemon=True)
        self._thread.start()
        self._ready.wait(timeout=2.0)
        return self.ok

    def _loop(self, mods: int, vk: int) -> None:
        self._tid = int(kernel32.GetCurrentThreadId())
        registered = user32.RegisterHotKey(None, self.HOTKEY_ID, mods, vk)
        if not registered:
            self.error = f"快捷键 {self.text} 注册失败（可能被其它程序占用）"
            log.warning(self.error)
            self._ready.set()
            return
        self.ok = True
        self._ready.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY and msg.wParam == self.HOTKEY_ID:
                try:
                    self.callback()
                except Exception:  # noqa: BLE001
                    log.exception("热键回调异常")
        user32.UnregisterHotKey(None, self.HOTKEY_ID)
        log.info("热键线程退出")

    def stop(self) -> None:
        if self._tid is not None:
            user32.PostThreadMessageW(self._tid, WM_QUIT, 0, 0)
            self._tid = None
