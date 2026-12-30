"""单实例限制：命名互斥体。

第二个实例启动时直接退出，并通过已存在实例的隐藏窗口唤起其主界面。
"""

from __future__ import annotations

import ctypes
import logging
import os

from ..core.constants import MUTEX_NAME

log = logging.getLogger(__name__)

ERROR_ALREADY_EXISTS = 183
MUTEX_ALL_ACCESS = 0x1F0001


class SingleInstance:
    """用法：`guard = SingleInstance(); if guard.already_running: exit`。"""

    def __init__(self, suffix: str = "") -> None:
        user = os.environ.get("USERNAME", "user")
        name = MUTEX_NAME.format(user=user)
        if suffix:
            name = f"{name}.{suffix}"
        self.name = name
        self.already_running = False
        self._handle: int | None = None
        try:
            kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
            kernel32.CreateMutexW.restype = ctypes.c_void_p
            handle = kernel32.CreateMutexW(None, False, self.name)
            last_error = kernel32.GetLastError()
            if not handle:
                log.warning("创建互斥体失败，跳过单实例检查")
                return
            self._handle = handle
            self.already_running = last_error == ERROR_ALREADY_EXISTS
        except (AttributeError, OSError) as exc:
            log.warning("单实例检查异常，按首实例继续: %s", exc)

    def release(self) -> None:
        if self._handle:
            try:
                ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(self._handle))  # type: ignore[attr-defined]
            except (AttributeError, OSError):
                pass
            self._handle = None
