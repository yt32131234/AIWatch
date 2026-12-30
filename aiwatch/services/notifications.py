"""WeChat notification orchestration: template, dedupe, deferred retry when offline."""
from __future__ import annotations

import logging
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from .wechat import WeChatBridge

log = logging.getLogger(__name__)


def render_template(template: str, *, agent: str, summary: str) -> str:
    now = datetime.now()
    values = {"agent": agent or "智能体", "summary": (summary or "任务已完成")[:120], "time": now.strftime("%H:%M"), "date": now.strftime("%Y-%m-%d")}
    try:
        return str(template).format_map(values)
    except Exception:
        return f"AI 任务已完成，等待下一条指令。\n智能体：{values['agent']}\n摘要：{values['summary']}"


class WeChatNotifier:
    def __init__(self, state_dir: Path, config_provider: Callable[[], Any], on_change: Callable[[], None] | None = None,
                 on_log: Callable[[str, str], None] | None = None) -> None:
        self.config_provider = config_provider
        self.on_change = on_change
        self.on_log = on_log
        self.bridge = WeChatBridge(Path(state_dir), on_event=self._on_event)
        self._lock = threading.RLock()
        self._queue: deque[dict[str, Any]] = deque(maxlen=20)
        self._recent: dict[str, float] = {}
        self._last_sent: dict[str, Any] = {}

    def start(self) -> None:
        cfg = self.config_provider().wechat
        if not cfg.enabled:
            return
        if self.bridge.start():
            threading.Thread(target=self._boot_refresh, name="WeChatBoot", daemon=True).start()

    def _boot_refresh(self) -> None:
        try:
            self.bridge.call("health.check", timeout=15)
            self.bridge.refresh()
            self._flush()
        except Exception:
            log.debug("wechat boot refresh failed", exc_info=True)

    def stop(self) -> None:
        self.bridge.stop()

    def apply_config(self, cfg: Any) -> None:
        if not cfg.wechat.enabled:
            self.bridge.stop()
        else:
            self.start()

    def _on_event(self, event: str, data: dict[str, Any]) -> None:
        if event in ("login.connected", "pair.completed", "connection.connected"):
            threading.Thread(target=self._flush, name="WeChatFlush", daemon=True).start()
        if event == "login.qr_ready":
            self._log("info", "已生成微信官方登录二维码，请用微信扫码")
        elif event == "login.scanned":
            self._log("info", "已扫码，请在手机上确认登录")
        elif event == "login.connected":
            self._log("success", "微信机器人已连接，请向它发送任意消息完成提醒绑定")
        elif event == "pair.completed":
            self._log("success", "微信提醒已绑定，可以发送测试消息")
        elif event in ("login.error", "connection.error"):
            self._log("error", str(data.get("message") or "微信微信出现异常"))
        if self.on_change:
            try:
                self.on_change()
            except Exception:
                pass

    def _log(self, level: str, text: str) -> None:
        if self.on_log:
            try:
                self.on_log(level, text)
            except Exception:
                pass

    def notify(self, *, agent: str, summary: str, kind: str = "complete") -> dict[str, Any]:
        cfg = self.config_provider().wechat
        if not cfg.enabled:
            return {"ok": True, "skipped": "disabled"}
        if kind == "pending" and not cfg.notify_on_pending:
            return {"ok": True, "skipped": "pending-off"}
        text = render_template(cfg.message_template, agent=agent, summary=summary)
        now = time.time()
        fingerprint = f"{agent}|{kind}"
        with self._lock:
            if now - self._recent.get(fingerprint, 0.0) < max(1.0, float(cfg.dedupe_window_s)):
                return {"ok": True, "skipped": "dedupe"}
            self._recent[fingerprint] = now
        state = self.bridge.state
        if not (state.get("connected") and state.get("paired")):
            with self._lock:
                self._queue.append({"text": text, "agent": agent, "ts": now})
            self._log("info", "微信暂未连接或未绑定，提醒已排队，绑定后自动补发")
            return {"ok": True, "queued": True}
        result = self.bridge.call("notification.send", {"text": text}, timeout=30)
        self._remember(agent, text, result)
        return result

    def _flush(self) -> None:
        if not (self.bridge.state.get("connected") and self.bridge.state.get("paired")):
            return
        while True:
            with self._lock:
                if not self._queue:
                    return
                item = self._queue.popleft()
            res = self.bridge.call("notification.send", {"text": item["text"]}, timeout=30)
            self._remember(item.get("agent", ""), item["text"], res)
            if not res.get("ok"):
                with self._lock:
                    self._queue.appendleft(item)
                return

    def _remember(self, agent: str, text: str, result: dict[str, Any]) -> None:
        with self._lock:
            self._last_sent = {"ok": bool(result.get("ok")), "at": time.time(), "agent": agent, "text": text,
                               "error": (result.get("error") or {}).get("message", "") if not result.get("ok") else ""}
        if result.get("ok"):
            self._log("success", f"已通过微信发送完成提醒（{agent or '智能体'}）")
        else:
            self._log("error", f"微信提醒发送失败：{self._last_sent.get('error') or '未知错误'}")

    def test(self) -> dict[str, Any]:
        cfg = self.config_provider().wechat
        text = render_template(cfg.message_template, agent="测试会话", summary="微信提醒测试")
        res = self.bridge.call("notification.test", {"text": text}, timeout=30)
        self._remember("测试", text, res)
        return res

    def status(self) -> dict[str, Any]:
        st = self.bridge.status()
        with self._lock:
            st.update(queue_size=len(self._queue), last_sent=dict(self._last_sent))
        return st
