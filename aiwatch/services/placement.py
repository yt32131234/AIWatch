"""窗口摆放与最小化：Win32 实现 + 快照恢复。

安全边界（必须遵守）：
- 只发 SC_MINIMIZE / ShowWindow(SW_MINIMIZE)，**绝不发 WM_CLOSE、绝不 TerminateProcess**；
- 最小化失败时退化为「移出所有显示器可见范围」，位置先存快照，恢复时按快照还原；
- 每次操作后读回状态校验，失败记日志并返回 False。
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any, Sequence

import win32con
import win32gui

from ..core.constants import ICONIC_CHECK_TIMEOUT_S
from ..core.models import Rect, WindowInfo
from . import windows as win_svc

log = logging.getLogger(__name__)

SWP_FLAGS = win32con.SWP_NOZORDER | win32con.SWP_NOACTIVATE | win32con.SWP_NOOWNERZORDER


@dataclass(frozen=True, slots=True)
class PlacementResult:
    hwnd: int
    ok: bool
    method: str = ""
    detail: str = ""


def snapshot(windows: Sequence[WindowInfo]) -> list[dict[str, Any]]:
    """把窗口状态折成可 JSON 化记录（用于崩溃恢复）。"""
    records: list[dict[str, Any]] = []
    for window in windows:
        records.append(
            {
                "hwnd": int(window.hwnd),
                "pid": int(window.pid),
                "exe_name": window.exe_name,
                "class_name": window.class_name,
                "title": window.title[:120],
                "rect": list(window.rect.as_tuple()) if window.rect else None,
                "iconic": bool(window.iconic),
                "placement": win_svc.placement_of(window.hwnd),
            }
        )
    return records


def pump_wait(predicate, timeout: float, interval: float = 0.02) -> bool:
    """边泵消息边等条件成立。

    最小化/还原是跨消息循环的请求：只 sleep 不泵消息时，窗口状态可能一直不刷新。
    """
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            win32gui.PumpWaitingMessages()
        except (win32gui.error, OSError):
            pass
        try:
            if predicate():
                return True
        except (win32gui.error, OSError):
            return False
        time.sleep(interval)
    return False


def _wait_iconic(hwnd: int, timeout: float = ICONIC_CHECK_TIMEOUT_S) -> bool:
    return pump_wait(lambda: bool(win32gui.IsIconic(hwnd)), timeout)


def _wait_not_iconic(hwnd: int, timeout: float = 0.6) -> bool:
    return pump_wait(lambda: not win32gui.IsIconic(hwnd), timeout)


def minimize(hwnd: int, offscreen: Rect | None = None) -> PlacementResult:
    """最小化窗口；必要时退化为移出屏幕。"""
    if not win_svc.exists(hwnd):
        return PlacementResult(hwnd, False, "missing", "窗口已不存在")
    try:
        if win32gui.IsIconic(hwnd):
            return PlacementResult(hwnd, True, "iconic", "原本已最小化")
    except (win32gui.error, OSError):
        return PlacementResult(hwnd, False, "error", "查询最小化状态失败")

    # 方案 1：SC_MINIMIZE（对自绘标题栏应用最友好）
    try:
        win32gui.PostMessage(hwnd, win32con.WM_SYSCOMMAND, win32con.SC_MINIMIZE, 0)
        if _wait_iconic(hwnd):
            return PlacementResult(hwnd, True, "syscommand", "SC_MINIMIZE 生效")
    except (win32gui.error, OSError) as exc:
        log.debug("SC_MINIMIZE 失败 hwnd=%#x: %s", hwnd, exc)

    # 方案 2：ShowWindow(SW_MINIMIZE)
    try:
        win32gui.ShowWindow(hwnd, win32con.SW_MINIMIZE)
        if _wait_iconic(hwnd):
            return PlacementResult(hwnd, True, "showwindow", "SW_MINIMIZE 生效")
    except (win32gui.error, OSError) as exc:
        log.debug("SW_MINIMIZE 失败 hwnd=%#x: %s", hwnd, exc)

    # 方案 3：移到所有显示器的右外侧（不保证最小化，但用户看不到）
    target = offscreen or Rect(20000, 0, 21000, 600)
    try:
        win32gui.SetWindowPos(hwnd, 0, target.left, target.top, 0, 0, SWP_FLAGS | win32con.SWP_NOSIZE)
        return PlacementResult(hwnd, True, "offscreen", f"已移至 ({target.left},{target.top})")
    except (win32gui.error, OSError) as exc:
        return PlacementResult(hwnd, False, "failed", f"三种方式均失败: {exc}")


def restore(hwnd: int) -> PlacementResult:
    if not win_svc.exists(hwnd):
        return PlacementResult(hwnd, False, "missing", "窗口已不存在")
    try:
        if not win32gui.IsIconic(hwnd):
            return PlacementResult(hwnd, True, "restore", "本来就没最小化")
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        if _wait_not_iconic(hwnd, timeout=1.0):
            return PlacementResult(hwnd, True, "restore", "已还原")
        return PlacementResult(hwnd, False, "restore_failed", "还原后仍是最小化")
    except (win32gui.error, OSError) as exc:
        return PlacementResult(hwnd, False, "error", str(exc))


def move_to(hwnd: int, rect: Rect) -> PlacementResult:
    """还原并移动到指定矩形；反复用原尺寸校验，越界则夹回工作区。"""
    if not win_svc.exists(hwnd):
        return PlacementResult(hwnd, False, "missing", "窗口已不存在")
    try:
        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            if not _wait_not_iconic(hwnd, timeout=1.0):
                return PlacementResult(hwnd, False, "restore_failed", "还原失败，无法摆放")
        target = rect
        win32gui.SetWindowPos(
            hwnd,
            0,
            target.left,
            target.top,
            target.width,
            target.height,
            SWP_FLAGS,
        )
        actual = win_svc.window_rect(hwnd)
        if actual is None:
            return PlacementResult(hwnd, True, "setwindowpos", "已设置位置")
        # DWM 边框会造成 8~16px 偏差：宽高近似即可，位置按实际回读夹回。
        if abs(actual.width - target.width) > 24 or abs(actual.height - target.height) > 24:
            clamped = actual.clamp_into(target)
            if (clamped.left, clamped.top) != (actual.left, actual.top):
                win32gui.SetWindowPos(
                    hwnd, 0, clamped.left, clamped.top, clamped.width, clamped.height, SWP_FLAGS
                )
        return PlacementResult(hwnd, True, "setwindowpos", f"实际 {actual.as_tuple()}")
    except (win32gui.error, OSError) as exc:
        return PlacementResult(hwnd, False, "error", str(exc))


def restore_snapshot(records: Sequence[dict[str, Any]]) -> int:
    """按快照还原窗口位置（只处理仍存在且 hwnd 未被复用的窗口）。"""
    restored = 0
    for record in records:
        try:
            hwnd = int(record.get("hwnd") or 0)
            if not hwnd or not win32gui.IsWindow(hwnd):
                continue
            if win_svc.pid_of(hwnd) != int(record.get("pid") or -1):
                continue  # hwnd 被复用，直接跳过
            placement = record.get("placement") or {}
            rect = record.get("rect") or placement.get("normal")
            if record.get("iconic") or int(placement.get("show") or 0) in (2, 6, 7):
                try:
                    win32gui.ShowWindow(hwnd, win32con.SW_SHOWMINNOACTIVE)
                except (win32gui.error, OSError):
                    pass
                restored += 1
                continue
            if rect:
                move_to(hwnd, Rect.from_tuple(tuple(int(v) for v in rect)))
            else:
                restore(hwnd)
            if int(placement.get("show") or 0) == 3:
                try:
                    win32gui.ShowWindow(hwnd, win32con.SW_MAXIMIZE)
                except (win32gui.error, OSError):
                    pass
            restored += 1
        except (win32gui.error, OSError, ValueError, TypeError) as exc:
            log.debug("还原窗口失败: %s", exc)
    return restored
