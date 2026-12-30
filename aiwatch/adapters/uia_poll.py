"""UIA 轮询：把「生成中 → 等待输入」的跳变变成一次完成事件。

只在 signals.poll_enabled 且 signals.uia_enabled 时启动；
采样失败 / 看不出状态 / 前台不是目标窗口 都直接跳过，宁可不通知也不误报。
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

from ..core.models import TaskEvent
from ..services import uia
from ..services import windows as win_svc

log = logging.getLogger(__name__)


class UiaPoller:
    def __init__(self, runtime: Any, config: Any) -> None:
        self.runtime = runtime
        self.config = config
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._state: dict[str, bool] = {}
        self.error = ""

    # ------------------------------------------------------------ 生命周期
    def wanted(self) -> bool:
        signal = self.config.signal
        return bool(signal.poll_enabled and signal.uia_enabled)

    def start(self) -> bool:
        if not self.wanted():
            return False
        if uia.info().get("available") is False:
            self.error = uia.info().get("error") or "UIA 不可用"
            return False
        if self._thread is not None and self._thread.is_alive():
            return True
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="aiwatch-uia", daemon=True)
        self._thread.start()
        log.info("UIA 轮询已启动，间隔 %.1fs", self._interval())
        return True

    def stop(self) -> None:
        self._stop.set()
        thread = self._thread
        if thread is not None:
            thread.join(timeout=2.0)
        self._thread = None

    def apply_config(self, config: Any) -> None:
        self.config = config
        self._state.clear()
        if self.wanted():
            self.start()
        else:
            self.stop()

    # ------------------------------------------------------------ 采样循环
    def _interval(self) -> float:
        return max(1.0, min(60.0, float(self.config.signal.poll_interval_s or 3.0)))

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                for agent in list(self.config.agents):
                    if self._stop.is_set():
                        break
                    if not agent.enabled:
                        continue
                    self._tick(agent.id)
            except Exception:  # noqa: BLE001 - 轮询线程不能死
                log.exception("UIA 轮询异常")
            self._stop.wait(self._interval())

    def _tick(self, agent_id: str) -> None:
        window = self.runtime.resolve_window(agent_id)
        if window is None:
            return
        result = uia.sample(window.hwnd)
        busy = result.get("busy")
        if busy is None:
            return
        previous = self._state.get(agent_id)
        self._state[agent_id] = bool(busy)
        if previous is True and busy is False:
            log.info("UIA 采样：%s 完成了一轮（%s）", agent_id, ",".join(result.get("signals") or []))
            self.runtime.handle(
                TaskEvent(
                    source="uia",
                    agent_id=agent_id,
                    kind="done",
                    session_id=f"uia-{window.hwnd}",
                    summary="UIA 两态采样：界面从生成中变回等待输入",
                )
            )


__all__ = ["UiaPoller"]
