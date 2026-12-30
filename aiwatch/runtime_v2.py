"""AIWatch 2.0 runtime: base runtime + WeChat completion alerts + pause/resume."""
from __future__ import annotations

import logging
import threading
import time
from collections import deque
from typing import Any, Callable

from .core.constants import VERSION
from .core.models import TaskEvent
from .runtime import Runtime
from .services.notifications import WeChatNotifier

log = logging.getLogger(__name__)


class RuntimeV2(Runtime):
    def __init__(self, config, paths, store, hud=None, on_change=None) -> None:
        super().__init__(config, paths, store, hud=hud, on_change=on_change)
        self._deferred_lock = threading.RLock()
        self._deferred: dict[tuple[str, str], TaskEvent] = {}
        self.paused = False
        self.activity: deque[dict[str, Any]] = deque(maxlen=40)
        self.wechat = WeChatNotifier(paths.root / "wechat", lambda: self.config, on_change=self._notify, on_log=self._activity_log)
        self._activity_log("info", "AIWatch 2.0 已就绪")

    # ------------------------------------------------------------ lifecycle
    def start(self) -> bool:
        ok = super().start()
        try:
            self.wechat.start()
        except Exception:
            log.exception("wechat start failed")
        self._activity_log("success" if ok else "error", f"监听端口 {self.http.port}" if ok else f"监听失败：{self.http.error}")
        return ok

    def stop(self) -> None:
        try:
            self.wechat.stop()
        except Exception:
            log.exception("wechat stop failed")
        super().stop()

    def apply_config(self, config) -> None:
        super().apply_config(config)
        try:
            self.wechat.apply_config(config)
        except Exception:
            log.exception("wechat config update failed")
        self._activity_log("info", "设置已保存并应用")

    # ------------------------------------------------------------ events
    def handle(self, event: TaskEvent) -> dict[str, Any]:
        if self.paused:
            if event.kind in ("done", "pending") and event.agent_id != "__stop__":
                with self._deferred_lock:
                    self._deferred[(event.agent_id, event.session_id)] = event
                    while len(self._deferred) > 64:
                        self._deferred.pop(next(iter(self._deferred)))
            return {"transition": "paused", "actions": [], "deferred": True}
        result = super().handle(event)
        kind = str(result.get("transition") or "")
        if kind in ("complete", "pending") and event.agent_id != "__stop__":
            self._notify_wechat(event.agent_id, event.summary, "complete" if kind == "complete" else "pending")
        return result

    def confirm(self, agent_id: str, session_id: str = "") -> dict[str, Any]:
        result = super().confirm(agent_id, session_id)
        if result.get("ok") and result.get("transition") not in (None, "noop"):
            session = self._pick(agent_id, session_id)
            self._notify_wechat(agent_id, session.summary if session else "人工确认", "complete")
        return result

    def _notify_wechat(self, agent_id: str, summary: str, kind: str) -> None:
        display = self.agent_display(agent_id)
        threading.Thread(target=self.wechat.notify, kwargs={"agent": display, "summary": summary or "任务已完成", "kind": kind},
                         name="WeChatNotify", daemon=True).start()

    def pause(self) -> dict[str, Any]:
        self.paused = True
        self._activity_log("warning", "自动接管已暂停：任务状态继续收集，恢复后统一处理")
        self._notify()
        return {"ok": True, "paused": True}

    def resume(self) -> dict[str, Any]:
        with self._deferred_lock:
            items = list(self._deferred.values())
            self._deferred.clear()
            self.paused = False
        self._activity_log("info", f"已恢复自动接管，处理 {len(items)} 条延后事件")
        for event in items:
            try:
                super().handle(event)
            except Exception:
                log.exception("deferred event failed")
        self._notify()
        return {"ok": True, "paused": False, "replayed": len(items)}

    def _activity_log(self, level: str, text: str) -> None:
        self.activity.appendleft({"at": time.time(), "level": level, "text": text})

    def snapshot(self) -> dict[str, Any]:
        snap = super().snapshot()
        snap.update({"version": VERSION, "paused": self.paused, "wechat": self.wechat.status(), "activity": list(self.activity)[:12],
                     "deferred_count": len(self._deferred),
                     "minimized_count": len(self.entertainment.pending_records())})
        return snap
