"""Win32 窗口服务：枚举、识别、工作区、前台激活。

约定
- 一切坐标在「物理像素」下计算；进程启动时调用 enable_dpi_awareness()。
- 只读操作失败返回 None/空列表，并记 debug 日志，绝不抛出到上层。
"""

from __future__ import annotations

import ctypes
import logging
import time
from dataclasses import dataclass
from ctypes import wintypes
from typing import Optional

import psutil
import win32api
import win32con
import win32gui
import win32process

from ..core.models import Rect, WindowInfo

log = logging.getLogger(__name__)

DWMWA_CLOAKED = 14
SW_RESTORE = 9

_NAME_CACHE: dict[int, str] = {}


# --------------------------------------------------------------------- DPI
def enable_dpi_awareness() -> None:
    """系统级 DPI 感知，避免缩放环境坐标错位。"""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # type: ignore[attr-defined]
        return
    except (AttributeError, OSError):
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()  # type: ignore[attr-defined]
    except (AttributeError, OSError):
        log.debug("设置 DPI 感知失败，按默认继续")


# --------------------------------------------------------------------- 进程名
def process_name(pid: int) -> str:
    cached = _NAME_CACHE.get(pid)
    if cached is not None:
        return cached
    name = ""
    try:
        name = psutil.Process(pid).name()
    except (psutil.Error, OSError):
        name = ""
    _NAME_CACHE[pid] = name
    return name


def clear_process_cache() -> None:
    _NAME_CACHE.clear()


# --------------------------------------------------------------------- 工作区
def _monitor_info(monitor: int) -> tuple[Rect, Rect] | None:
    try:
        info = win32api.GetMonitorInfo(monitor)
    except (win32api.error, OSError):
        return None
    work = Rect.from_tuple(tuple(info["Work"]))
    full = Rect.from_tuple(tuple(info["Monitor"]))
    return full, work


def work_area() -> Rect:
    """主显示器工作区（排除任务栏）；失败时退回屏幕尺寸。"""
    monitor = win32api.MonitorFromPoint((0, 0), win32con.MONITOR_DEFAULTTOPRIMARY)
    info = _monitor_info(monitor)
    if info is None:
        width = win32api.GetSystemMetrics(win32con.SM_CXSCREEN)
        height = win32api.GetSystemMetrics(win32con.SM_CYSCREEN)
        return Rect(0, 0, width, height)
    return info[1]


def monitor_rect() -> Rect:
    monitor = win32api.MonitorFromPoint((0, 0), win32con.MONITOR_DEFAULTTOPRIMARY)
    info = _monitor_info(monitor)
    if info is None:
        return work_area()
    return info[0]


def taskbar_height() -> int:
    work = work_area()
    monitor = monitor_rect()
    return max(0, monitor.height - work.height)


# --------------------------------------------------------------------- 枚举
def is_cloaked(hwnd: int) -> bool:
    """DWM 幽灵窗口（切走的 UWP/虚拟桌面）不应参与匹配。"""
    try:
        value = win32gui.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED)
        return bool(value)
    except (win32gui.error, AttributeError, OSError):
        return False


def window_rect(hwnd: int) -> Optional[Rect]:
    try:
        left, top, right, bottom = win32gui.GetWindowRect(hwnd)
        return Rect(left, top, right, bottom)
    except (win32gui.error, OSError):
        return None


def _describe(hwnd: int) -> Optional[WindowInfo]:
    try:
        if not win32gui.IsWindow(hwnd):
            return None
        class_name = win32gui.GetClassName(hwnd) or ""
        title = win32gui.GetWindowText(hwnd) or ""
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        visible = bool(win32gui.IsWindowVisible(hwnd))
        iconic = bool(win32gui.IsIconic(hwnd))
        if not visible and not iconic:
            return None
        return WindowInfo(
            hwnd=int(hwnd),
            pid=int(pid),
            exe_name=process_name(int(pid)),
            class_name=class_name,
            title=title,
            rect=window_rect(hwnd),
            visible=visible,
            iconic=iconic,
            cloaked=is_cloaked(hwnd),
        )
    except (win32gui.error, OSError, ValueError) as exc:
        log.debug("描述窗口失败 hwnd=%#x: %s", hwnd, exc)
        return None


def enumerate_windows() -> list[WindowInfo]:
    """枚举所有顶层窗口（含已最小化的），过滤幽灵窗口与零尺寸窗口。"""
    found: list[WindowInfo] = []

    def _callback(hwnd: int, _param: object) -> bool:
        info = _describe(hwnd)
        if info is None:
            return True
        if info.cloaked:
            return True
        if info.rect is not None and (info.rect.width <= 0 or info.rect.height <= 0):
            return True
        found.append(info)
        return True

    try:
        win32gui.EnumWindows(_callback, None)
    except (win32gui.error, OSError) as exc:
        log.warning("枚举窗口中断: %s", exc)
    return found


def find_windows_by_pid(pid: int) -> list[WindowInfo]:
    return [info for info in enumerate_windows() if info.pid == pid]


def main_window_of_pid(pid: int) -> Optional[WindowInfo]:
    """挑该进程「最像主窗口」的一个：优先可见、非最小化、面积大。"""
    candidates = [info for info in find_windows_by_pid(pid) if info.rect is not None]
    if not candidates:
        return None

    def _score(info: WindowInfo) -> tuple[int, int]:
        area = info.rect.width * info.rect.height if info.rect else 0
        return (0 if info.visible else 1, -area)

    return sorted(candidates, key=_score)[0]


# --------------------------------------------------------------------- 前台
def set_foreground(hwnd: int) -> bool:
    """尽量把窗口切到前台；被系统拒绝则返回 False（调用方降级到闪烁提示）。

    Windows 有「前台锁」：后台进程直接 SetForegroundWindow 经常静默失败。
    这里按成功率从高到低依次尝试：
      1) 已在前台 → 直接成功
      2) AttachThreadInput 挂到目标线程再 SetForegroundWindow
      3) 模拟按一下 Alt 解锁前台锁，再 SetForegroundWindow
      4) SetWindowPos(HWND_TOP) + BringWindowToTop 后重试
    最后用 GetForegroundWindow 校验，避免假成功。
    """
    import time as _time

    def _is_front() -> bool:
        try:
            return win32gui.GetForegroundWindow() == hwnd
        except (win32gui.error, OSError):
            return False

    try:
        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, SW_RESTORE)
            _time.sleep(0.12)
        if _is_front():
            return True

        target_thread, _ = win32process.GetWindowThreadProcessId(hwnd)
        current_thread = win32api.GetCurrentThreadId()

        def _attach_pair() -> bool:
            if not target_thread or target_thread == current_thread:
                return False
            try:
                win32process.AttachThreadInput(current_thread, target_thread, True)
                return True
            except win32process.error:
                return False

        attached = _attach_pair()
        try:
            win32gui.SetForegroundWindow(hwnd)
        except win32gui.error:
            pass
        finally:
            if attached:
                try:
                    win32process.AttachThreadInput(current_thread, target_thread, False)
                except win32process.error:
                    pass
        if _is_front():
            return True

        # 前台锁：Windows 允许「刚接收到输入」的进程抢占前台，按一下 Alt 即可
        try:
            win32api.keybd_event(win32con.VK_MENU, 0, 0, 0)
            win32api.keybd_event(win32con.VK_MENU, 0, win32con.KEYEVENTF_KEYUP, 0)
        except (win32api.error, OSError):
            pass
        attached = _attach_pair()
        try:
            win32gui.SetForegroundWindow(hwnd)
        except win32gui.error:
            pass
        finally:
            if attached:
                try:
                    win32process.AttachThreadInput(current_thread, target_thread, False)
                except win32process.error:
                    pass
        if _is_front():
            return True

        try:
            win32gui.SetWindowPos(
                hwnd,
                win32con.HWND_TOP,
                0,
                0,
                0,
                0,
                win32con.SWP_NOMOVE | win32con.SWP_NOSIZE | win32con.SWP_SHOWWINDOW,
            )
            win32gui.BringWindowToTop(hwnd)
            win32gui.SetForegroundWindow(hwnd)
        except (win32gui.error, OSError):
            pass
        return _is_front()
    except (win32gui.error, OSError, win32process.error) as exc:
        log.info("切换前台失败 hwnd=%#x: %s", hwnd, exc)
        return False


def flash_taskbar(hwnd: int) -> None:
    """前台抢占失败时的降级提示。"""
    try:
        info = win32gui.GetWindowLong(hwnd, win32con.GWL_STYLE)
        _ = info
        win32gui.FlashWindowEx(
            hwnd,
            win32con.FLASHW_ALL | win32con.FLASHW_TIMERNOFG,
            0,
            0,
        )
    except (win32gui.error, OSError):
        pass


def foreground_hwnd() -> int:
    try:
        return int(win32gui.GetForegroundWindow())
    except (win32gui.error, OSError):
        return 0


def exists(hwnd: int) -> bool:
    try:
        return bool(win32gui.IsWindow(hwnd))
    except (win32gui.error, OSError):
        return False


def pid_of(hwnd: int) -> int:
    try:
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        return int(pid)
    except (win32process.error, OSError):
        return 0


# --------------------------------------------------------------------- 恢复/置前校验
@dataclass(frozen=True, slots=True)
class WindowState:
    exists: bool
    pid: int
    visible: bool
    iconic: bool
    zoomed: bool
    rect: Optional[Rect]
    foreground_hwnd: int
    is_foreground: bool
    intersects_monitor: bool


@dataclass(frozen=True, slots=True)
class FocusResult:
    hwnd: int
    restored: bool
    focused: bool
    foreground_hwnd: int
    detail: str = ""


def _placement_rect(hwnd: int) -> Optional[Rect]:
    """返回 WINDOWPLACEMENT 的正常/最大化还原矩形；最小化窗口用它评估面积。"""
    try:
        placement = win32gui.GetWindowPlacement(hwnd)
        # (flags, showCmd, ptMin, ptMax, normalRect)
        if len(placement) >= 5 and placement[4]:
            return Rect.from_tuple(tuple(int(v) for v in placement[4]))
    except (win32gui.error, OSError, ValueError, TypeError):
        pass
    return None


def window_restore_rect(hwnd: int) -> Optional[Rect]:
    """正常还原矩形：优于最小化窗口的 -32000 异常矩形。"""
    try:
        if win32gui.IsIconic(hwnd) or win32gui.GetWindowPlacement(hwnd)[1] == win32con.SW_SHOWMAXIMIZED:
            return _placement_rect(hwnd) or window_rect(hwnd)
    except (win32gui.error, OSError):
        pass
    return window_rect(hwnd)


def placement_of(hwnd: int) -> dict:
    try:
        p = win32gui.GetWindowPlacement(hwnd)
        return {
            "flags": int(p[0]),
            "show": int(p[1]),
            "min": list(p[2]),
            "max": list(p[3]),
            "normal": list(p[4]),
        }
    except (win32gui.error, OSError, ValueError, TypeError):
        return {}


def inspect_window(hwnd: int) -> WindowState:
    now_exists = exists(int(hwnd or 0))
    if not now_exists:
        return WindowState(False, 0, False, False, False, None, foreground_hwnd(), False, False)
    try:
        visible = bool(win32gui.IsWindowVisible(hwnd))
        iconic = bool(win32gui.IsIconic(hwnd))
        zoomed = bool(win32gui.GetWindowPlacement(hwnd)[1] == win32con.SW_SHOWMAXIMIZED)
        rect = window_rect(hwnd)
        fg = foreground_hwnd()
        monitor = monitor_rect()
        intersects = bool(
            rect
            and rect.width > 0
            and rect.height > 0
            and rect.left < monitor.right
            and rect.right > monitor.left
            and rect.top < monitor.bottom
            and rect.bottom > monitor.top
        )
        return WindowState(True, pid_of(hwnd), visible, iconic, zoomed, rect, fg, fg == int(hwnd), intersects)
    except (win32gui.error, OSError):
        return WindowState(True, 0, False, False, False, None, foreground_hwnd(), False, False)


def ensure_restored_and_focused(
    hwnd: int,
    *,
    timeout_ms: int = 1800,
    stable_ms: int = 300,
    allow_activation: bool = True,
) -> FocusResult:
    """有限次数恢复并校验前台；失败时保持可见并闪烁任务栏，不无限抢焦点。"""
    deadline = time.monotonic() + max(0.05, timeout_ms / 1000.0)
    restored = False
    try:
        while time.monotonic() < deadline:
            if not exists(hwnd):
                return FocusResult(hwnd, False, False, foreground_hwnd(), "窗口已不存在")
            if not win32gui.IsIconic(hwnd):
                restored = True
                break
            try:
                win32gui.ShowWindow(hwnd, SW_RESTORE)
            except (win32gui.error, OSError):
                pass
            time.sleep(0.04)
        if not win32gui.IsIconic(hwnd):
            restored = True
        if allow_activation:
            for _ in range(3):
                if foreground_hwnd() == hwnd:
                    break
                set_foreground(hwnd)
                time.sleep(0.12)
                if foreground_hwnd() == hwnd:
                    break
        end = time.monotonic() + max(0.0, stable_ms / 1000.0)
        focused = False
        while time.monotonic() < end:
            time.sleep(0.03)
            if foreground_hwnd() != hwnd:
                focused = False
            elif not win32gui.IsIconic(hwnd):
                focused = True
        state = inspect_window(hwnd)
        restored = bool(state.exists and state.visible and not state.iconic)
        focused = bool(state.is_foreground and not state.iconic)
        if not focused:
            try:
                flash_taskbar(hwnd)
            except Exception:  # noqa: BLE001
                pass
        detail = "focused" if focused else ("restored_not_foreground" if restored else "restore_failed")
        return FocusResult(hwnd, restored, focused, state.foreground_hwnd, detail)
    except Exception as exc:  # noqa: BLE001
        return FocusResult(hwnd, restored, False, foreground_hwnd(), str(exc))
