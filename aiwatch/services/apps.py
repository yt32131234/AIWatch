"""娱乐 App 收起：按配置匹配窗口 → 快照 → 最小化。

一次「收起动作」= 一次 session：记录所有被收起的窗口与它们的最小化方式，
任务确认结束后可按配置还原（restore_previous）。
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from typing import Any, Iterable

from ..core.config import AppPreset
from ..core.matching import is_protected, matches
from ..core.models import WindowInfo
from . import placement, windows as win_svc

log = logging.getLogger(__name__)


@dataclass
class MinimizeSession:
    records: list[dict[str, Any]] = field(default_factory=list)
    windows: list[WindowInfo] = field(default_factory=list)

    @property
    def count(self) -> int:
        return len(self.records)


class EntertainmentManager:
    """线程安全：所有收起/还原动作串行执行。"""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._current = MinimizeSession()
        self._last_result: dict[str, Any] = {}

    # ------------------------------------------------------------ 匹配
    @staticmethod
    def find_targets(
        presets: Iterable[AppPreset],
        windows: Iterable[WindowInfo] | None = None,
        *,
        exclude_hwnds: set[int] | None = None,
    ) -> list[WindowInfo]:
        candidates = list(win_svc.enumerate_windows()) if windows is None else list(windows)
        protected = set(exclude_hwnds or ())
        rules = [preset.to_mapping() for preset in presets if preset.process or preset.title_re != ".+" or preset.class_re != ".+"]
        targets: list[WindowInfo] = []
        for window in candidates:
            if window.hwnd in protected:
                continue
            if is_protected(window):
                continue
            title = (window.title or "").strip()
            if title.startswith("AIWatch") or "Quiet Orbit" in title:
                continue
            if not window.visible:
                continue
            if not any(matches(rule, window) for rule in rules):
                continue
            targets.append(window)
        return targets

    # ------------------------------------------------------------ 收起
    def minimize_all(
        self,
        presets: Iterable[AppPreset],
        *,
        exclude_hwnds: set[int] | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            targets = self.find_targets(presets, exclude_hwnds=exclude_hwnds)
            session = MinimizeSession()
            offscreen = self._offscreen_rect()
            for window in targets:
                if window.iconic:
                    # 已经最小化的窗口不重复记快照，否则会把 -32000 的坐标当成原位置
                    continue
                result = placement.minimize(window.hwnd, offscreen)
                if result.ok:
                    session.windows.append(window)
                    record = {
                        "hwnd": window.hwnd,
                        "pid": window.pid,
                        "exe_name": window.exe_name,
                        "title": window.title[:120],
                        "method": result.method,
                        "rect": list(window.rect.as_tuple()) if window.rect else None,
                    }
                    session.records.append(record)
                else:
                    log.warning("收起失败 %s (%s): %s", window.title[:40], window.exe_name, result.detail)
            if session.records:
                # 多次「完成」会分别收起：累加记录，恢复时全部放回
                self._current.records.extend(session.records)
            self._last_result = {
                "targets": len(targets),
                "minimized": session.count,
                "records": list(session.records),
            }
            log.info("收起娱乐窗口: 命中 %d，成功 %d", len(targets), session.count)
            return self._last_result

    # ------------------------------------------------------------ 还原
    def restore_last(self) -> int:
        with self._lock:
            if not self._current.records:
                return 0
            restored = placement.restore_snapshot(self._current.records)
            self._current = MinimizeSession()
            return restored

    def last_result(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._last_result)

    def pending_records(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._current.records)

    @staticmethod
    def _offscreen_rect():
        try:
            monitor = win_svc.monitor_rect()
            return type(monitor)(monitor.right + 4000, monitor.top, monitor.right + 5000, monitor.bottom)
        except (AttributeError, OSError):
            return None
