"""运行时骨架：会话状态、事件队列、动作调度、对外快照。

线程模型：
- HTTP 线程只做校验 + `submit()` 入队；
- 单个 worker 线程顺序消费事件（窗口操作必须串行，避免互抢前台）；
- UI 线程通过 `snapshot()` 读状态，通过 `on_change` 回调被动刷新。
"""

from __future__ import annotations

import logging
import queue
import sys
import threading
import time
from collections import OrderedDict
from pathlib import Path
from dataclasses import replace as dc_replace
from datetime import datetime
from typing import Any, Mapping, Sequence, Callable, Iterable

from .adapters.http_in import EventServer
from .controller import Controller
from .core.config import Config, resolve_agent_id
from .core.constants import (
    DEDUPE_WINDOW_S,
    EVENT_KINDS,
    STRONG_SOURCES,
    WEAK_SOURCES,
    MAX_EVENT_BYTES,
)
from .core.engine import build_test_plan, plan as build_plan
from .core.models import AgentSession, SessionState, TaskEvent, TransitionKind, WindowInfo
from .core.state import confirm as state_confirm
from .core.state import reduce_event, reject as state_reject
from .services.apps import EntertainmentManager
from .services.paths import Paths
from .services.qq import QQNotifier
from .services.speech import SpeechService
from .services.store import Store
from .services.windows import (
    enumerate_windows,
    foreground_hwnd,
    main_window_of_pid,
    pid_of,
    process_name,
)
from .services import placement, windows as win_svc
from .core.matching import _process_hit, _process_list, matches

log = logging.getLogger(__name__)


def _own_exe() -> str:
    """本程序自己的 exe 名：解析智能体窗口时要排除自己。"""
    try:
        return Path(sys.executable).name.lower()
    except Exception:  # noqa: BLE001
        return "aiwatch.exe"

SessionKey = tuple[str, str]


class Runtime:
    def __init__(
        self,
        config: Config,
        paths: Paths,
        store: Store,
        hud: Callable[[str, str], None] | None = None,
        on_change: Callable[[], None] | None = None,
    ) -> None:
        self.config = config
        self.paths = paths
        self.store = store
        self._hud = hud
        self._on_change = on_change

        self._lock = threading.RLock()
        self._io_lock = threading.RLock()
        self._sessions: "OrderedDict[SessionKey, AgentSession]" = OrderedDict()
        self._last_hwnd: dict[str, int] = {}
        self._queue: "queue.Queue[TaskEvent]" = queue.Queue(maxsize=200)
        self._worker: threading.Thread | None = None
        self._stop = threading.Event()
        self._started_at = time.time()
        self.last_actions: list[dict[str, Any]] = []
        self.last_error = ""

        self.speech = SpeechService(config)
        self.qq = QQNotifier(config)
        self.entertainment = EntertainmentManager()
        self.controller = Controller(
            config=config,
            store=store,
            entertainment=self.entertainment,
            speech=self.speech,
            qq=self.qq,
            resolve_window=self.resolve_window,
            hud=hud,
            on_action=self._on_action,
        )
        self.http = EventServer(
            token=config.signal.token,
            sink=self.submit,
            status_provider=self.snapshot,
            port=config.signal.port or 0,
        )

    # ------------------------------------------------------------ 生命周期
    def start(self) -> bool:
        self.speech.start()
        self.qq.start()
        ok = self.http.start()
        if not ok and self.config.signal.port:
            # 配置端口被占用时退回随机端口，避免整个应用起不来；钩子靠回写的 port 找到我们
            log.warning("端口 %s 不可用（%s），改用随机端口", self.config.signal.port, self.http.error)
            self.http = EventServer(
                token=self.config.signal.token,
                sink=self.submit,
                status_provider=self.snapshot,
                port=0,
            )
            ok = self.http.start()
        if ok:
            self._sync_port()
        else:
            self.last_error = self.http.error
        self._worker = threading.Thread(target=self._loop, name="RuntimeWorker", daemon=True)
        self._worker.start()
        self._recover_on_start()
        return ok

    def _sync_port(self) -> None:
        """把真正监听成功的端口写回 config.json —— ZCode 钩子每次运行都会读它。"""
        try:
            actual = self.http.port
        except Exception:  # noqa: BLE001
            return
        if not actual or actual == self.config.signal.port:
            return
        self.config.signal.port = actual
        try:
            from .core.config import save as save_config

            save_config(self.config, self.paths.root)
        except Exception:  # noqa: BLE001
            log.debug("回写端口失败", exc_info=True)

    def stop(self) -> None:
        self._stop.set()
        self._queue.put(TaskEvent(source="manual", agent_id="__stop__", kind="progress"))
        if self._worker is not None:
            self._worker.join(timeout=3.0)
            self._worker = None
        self.http.stop()
        self.speech.shutdown()
        try:
            self.qq.stop()
        except Exception:  # noqa: BLE001
            pass

    def _recover_on_start(self) -> None:
        try:
            records = self.store.load_recovery()
            if not records:
                return
            if self.config.behavior.restore_on_start:
                restored = placement.restore_snapshot(records)
                log.info("启动恢复上次收起的 %d 个窗口", restored)
            self.store.clear_recovery()
        except Exception:  # noqa: BLE001
            log.exception("启动恢复失败")

    # ------------------------------------------------------------ 事件入口
    def submit(self, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        """HTTP 线程调用：校验 + 入队，毫秒级返回。"""
        event = TaskEvent.from_payload(payload)
        if not event.agent_id:
            return 400, {"ok": False, "error": "agent_id required"}
        if event.kind not in EVENT_KINDS:
            return 400, {"ok": False, "error": f"unknown kind {event.kind!r}"}
        if event.source not in STRONG_SOURCES and event.source not in WEAK_SOURCES:
            return 400, {"ok": False, "error": f"unknown source {event.source!r}"}
        try:
            self._queue.put_nowait(event)
        except queue.Full:
            return 429, {"ok": False, "error": "queue full"}
        return 202, {
            "ok": True,
            "queued": True,
            "agent_id": event.agent_id,
            "kind": event.kind,
            "session_id": event.session_id,
        }

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                event = self._queue.get(timeout=1.0)
            except queue.Empty:
                continue
            if event.agent_id == "__stop__":
                break
            try:
                self.handle(event)
            except Exception as exc:  # noqa: BLE001 - worker 不允许死
                self.last_error = f"处理事件异常: {exc}"
                log.exception("处理事件异常: %s", event)

    # ------------------------------------------------------------ 状态机
    def _key(self, agent_id: str, session_id: str) -> SessionKey:
        return (agent_id, (session_id or "")[-8:])

    def _session(self, event: TaskEvent) -> AgentSession:
        key = self._key(event.agent_id, event.session_id)
        with self._lock:
            session = self._sessions.get(key)
            if session is None:
                session = AgentSession(agent_id=event.agent_id, session_id=event.session_id)
                self._sessions[key] = session
                if len(self._sessions) > 64:  # 防止长时间运行无限增长
                    self._sessions.popitem(last=False)
            return session

    def handle(self, event: TaskEvent) -> dict[str, Any]:
        with self._io_lock:
            return self._handle(event)

    def _handle(self, event: TaskEvent) -> dict[str, Any]:
        """同步处理一个事件（worker 与测试共用）。"""
        started = time.monotonic()
        canonical = resolve_agent_id(self.config.agents, event.agent_id)
        if canonical and canonical != event.agent_id:
            event = dc_replace(event, agent_id=canonical)
        if event.turn_id and self.store.turn_was_processed(
            event.agent_id, event.session_id, event.turn_id, event.kind
        ):
            log.info("忽略已处理轮次: agent=%s turn=%s kind=%s", event.agent_id, event.turn_id, event.kind)
            return {"transition": TransitionKind.NOOP.value, "actions": [], "duplicate_turn": True}
        session = self._session(event)
        now = time.time()
        weak_confirm = self.config.signal.weak_requires_confirm and not self.config.behavior.auto_confirm_weak
        before = (session.state, session.turn_no)
        with self._lock:
            transition = reduce_event(session, event, now=now, weak_requires_confirm=weak_confirm)
        self.store.record_event(
            agent_id=event.agent_id,
            session_id=event.session_id,
            source=event.source,
            kind=event.kind,
            transition=transition.kind.value,
            summary=event.summary,
        )
        log.info(
            "事件 %s/%s %s:%s → %s (会话 %s, 用时 %.1fms)",
            event.agent_id,
            event.session_id[-8:] or "-",
            event.source,
            event.kind,
            transition.kind.value,
            session.session_id[-8:] or "-",
            (time.monotonic() - started) * 1000,
        )

        result: dict[str, Any] = {"transition": transition.kind.value, "actions": []}
        if transition.kind is TransitionKind.NOOP:
            return result
        if transition.kind is TransitionKind.START:
            self._remember_window(session.agent_id)
            if event.turn_id:
                self.store.mark_turn_processed(event.agent_id, event.session_id, event.turn_id, event.kind)
            return result

        display = self.agent_display(session.agent_id)
        done_count = self._done_count()
        agent_order = self._done_order(session.agent_id)
        plan = build_plan(transition, self.config, agent_display=display, done_count=done_count)
        if transition.kind is TransitionKind.COMPLETE:
            plan = dc_replace(plan, agent_ids=tuple(agent_order))
        report = self.controller.execute(plan, agent_order, done_count, session.summary)
        if event.turn_id and transition.kind is TransitionKind.COMPLETE:
            self.store.mark_turn_processed(event.agent_id, event.session_id, event.turn_id, event.kind)
        with self._lock:
            session.last_action_kind = transition.kind.value
            session.last_action_at = time.time()
            self.last_actions = (self.last_actions + [report])[-10:]
        result.update(
            {
                "actions": report.get("actions", []),
                "errors": report.get("errors", []),
                "done_count": done_count,
            }
        )
        self._notify()
        return result

    def confirm(self, agent_id: str, session_id: str = "") -> dict[str, Any]:
        with self._io_lock:
            return self._confirm(agent_id, session_id)

    def _confirm(self, agent_id: str, session_id: str = "") -> dict[str, Any]:
        session = self._pick(agent_id, session_id)
        if session is None:
            return {"ok": False, "error": "会话不存在"}
        with self._lock:
            transition = state_confirm(session, now=time.time())
        if transition.kind is TransitionKind.NOOP:
            return {"ok": True, "transition": "noop"}
        display = self.agent_display(agent_id)
        done_count = self._done_count()
        agent_order = self._done_order(agent_id)
        plan = build_plan(transition, self.config, agent_display=display, done_count=done_count)
        plan = dc_replace(plan, agent_ids=tuple(agent_order))
        report = self.controller.execute(plan, agent_order, done_count, session.summary)
        if session.last_turn_id:
            self.store.mark_turn_processed(agent_id, session.session_id, session.last_turn_id, "done")
        self.store.record_event(
            agent_id=agent_id,
            session_id=session.session_id,
            source="manual",
            kind="done",
            transition=transition.kind.value,
            summary="人工确认",
        )
        self._notify()
        return {"ok": True, "transition": transition.kind.value, "actions": report.get("actions", [])}

    def reject(self, agent_id: str, session_id: str = "") -> dict[str, Any]:
        with self._io_lock:
            return self._reject(agent_id, session_id)

    def _reject(self, agent_id: str, session_id: str = "") -> dict[str, Any]:
        session = self._pick(agent_id, session_id)
        if session is None:
            return {"ok": False, "error": "会话不存在"}
        with self._lock:
            transition = state_reject(session, now=time.time())
        self.store.record_event(
            agent_id=agent_id,
            session_id=session.session_id,
            source="manual",
            kind="progress",
            transition=transition.kind.value,
            summary="人工驳回",
        )
        self._notify()
        return {"ok": True, "transition": transition.kind.value}

    # ------------------------------------------------------------ 手动信号
    def foreground_agent(self) -> str | None:
        """当前前台窗口是哪个智能体（Ctrl+Alt+F10 的作用对象）。"""
        hwnd = foreground_hwnd()
        if not hwnd:
            return None
        try:
            pid = pid_of(hwnd)
            window = WindowInfo(
                hwnd=hwnd,
                pid=pid,
                exe_name=process_name(pid) or "",
                class_name="",
                title="",
                rect=None,
                visible=True,
                iconic=False,
            )
        except Exception:  # noqa: BLE001
            return None
        for agent in self.config.agents:
            if not agent.enabled:
                continue
            try:
                if matches(agent, window):
                    return agent.id
            except Exception:  # noqa: BLE001
                continue
        exe = (window.exe_name or "").lower()
        if exe:
            for agent in self.config.agents:
                if not agent.enabled:
                    continue
                names = {str(item).strip().lower() for item in (agent.process or ())}
                if agent.exe.strip().lower() in names:
                    names.add(agent.exe.strip().lower())
                if exe in names or agent.id.lower() + ".exe" == exe:
                    return agent.id
        return None

    def mark_done(self, agent_id: str = "") -> dict[str, Any]:
        """给没有 hook 的智能体（Trae / ChatGPT 网页等）一个手动「我完成了」入口。"""
        target = (agent_id or "").strip() or self.foreground_agent()
        if not target:
            enabled = [agent.id for agent in self.config.agents if agent.enabled]
            if not enabled:
                return {"ok": False, "error": "还没有可用的智能体配置"}
            target = enabled[0]
        event = TaskEvent(
            source="manual",
            agent_id=target,
            kind="done",
            session_id=f"manual-{target}",
            summary="手动标记：本轮已完成",
        )
        return {"agent_id": target, **self.handle(event)}

    # ------------------------------------------------------------ 配置热更新
    def apply_config(self, config: Config) -> None:
        """设置窗口保存后调用：不重启进程，直接换掉运行期配置。"""
        self.config = config
        self.controller.config = config
        try:
            self.speech.apply_config(config)
        except Exception:  # noqa: BLE001
            log.exception("语音配置更新失败")
        try:
            self.qq.apply_config(config)
        except Exception:  # noqa: BLE001
            log.exception("QQ 配置更新失败")
        poller = getattr(self, "poller", None)
        if poller is not None:
            try:
                poller.apply_config(config)
            except Exception:  # noqa: BLE001
                log.exception("UIA 轮询配置更新失败")
        self._notify()

    # ------------------------------------------------------------ 查询
    def agent_display(self, agent_id: str) -> str:
        for agent in self.config.agents:
            if agent.id == agent_id:
                return agent.name or agent_id
        return agent_id

    def _pick(self, agent_id: str, session_id: str = "") -> AgentSession | None:
        with self._lock:
            if session_id:
                return self._sessions.get((agent_id, session_id[-8:]))
            candidates = [s for (a, _), s in self._sessions.items() if a == agent_id]
            if not candidates:
                return None
            return max(candidates, key=lambda s: s.last_event_at)

    def _done_count(self) -> int:
        with self._lock:
            return sum(1 for s in self._sessions.values() if s.state is SessionState.DONE)

    def _done_order(self, current_agent: str) -> list[str]:
        """本次触发的智能体排第一，其余已完成的按最近动作时间倒序。"""
        with self._lock:
            done = [s for s in self._sessions.values() if s.state is SessionState.DONE]
        done.sort(key=lambda s: (s.agent_id != current_agent, -s.last_action_at, -s.last_event_at))
        order: list[str] = []
        for session in done:
            if session.agent_id not in order:
                order.append(session.agent_id)
        if current_agent not in order:
            order.insert(0, current_agent)
        return order

    def sessions(self) -> list[dict[str, Any]]:
        with self._lock:
            items = list(self._sessions.values())
        out = []
        for session in items:
            out.append(
                {
                    "agent_id": session.agent_id,
                    "display": self.agent_display(session.agent_id),
                    "session_id": session.session_id,
                    "state": session.state.value,
                    "turn_no": session.turn_no,
                    "summary": session.summary[:200],
                    "last_source": session.last_source,
                    "last_event_at": session.last_event_at,
                    "last_action_kind": session.last_action_kind,
                }
            )
        out.sort(key=lambda item: -item["last_event_at"])
        return out

    def restore_previous(self) -> int:
        """UI/热键入口：恢复上一次分屏与收起前的窗口。"""
        with self._io_lock:
            return self.controller.restore_previous()

    # ------------------------------------------------------------ 主页测试通知
    def test_notification(self) -> dict[str, Any]:
        """真实联动测试：不发完成事件、不写已完成计数、不发手机通知。"""
        if not self._io_lock.acquire(blocking=False):
            return {"ok": False, "error": "正在执行上一轮窗口动作，请稍候再试", "count": 0}
        try:
            enabled = [a for a in self.config.agents if a.enabled]
            if not enabled:
                return {"ok": False, "error": "没有启用的智能体，请先在「智能体」页启用", "count": 0}
            preferred = self.config.behavior.test_primary_agent_id.strip()
            primary = next((a for a in enabled if a.id == preferred), None) if preferred else None
            if primary is None:
                primary = next((a for a in enabled if a.id == "dsh-main"), enabled[0])
            ordered_ids = [primary.id] + [a.id for a in enabled if a.id != primary.id]
            targets: list[tuple[str, str, WindowInfo]] = []
            seen_hwnds: set[int] = set()
            for aid in ordered_ids:
                window = self.resolve_window(aid)
                if window is not None and window.hwnd not in seen_hwnds:
                    seen_hwnds.add(window.hwnd)
                    targets.append((aid, self.agent_display(aid), window))
            if not targets:
                return {
                    "ok": False,
                    "error": "没有找到可用的智能体窗口；请先打开智能体窗口，或在「智能体」页核对进程名与标题",
                    "count": 0,
                }
            agent_ids = tuple(aid for aid, _name, _w in targets)
            test_plan = build_test_plan(self.config, agent_ids)
            report = self.controller.execute(test_plan, list(agent_ids), len(targets), "主页测试通知")
            focus_by_hwnd = {int(item.get("hwnd", 0)): item for item in report.get("focus_results", [])}
            agents_out = []
            for aid, name, window in targets:
                fr = focus_by_hwnd.get(window.hwnd, {})
                agents_out.append(
                    {
                        "agent_id": aid,
                        "display": name,
                        "hwnd": window.hwnd,
                        "restored": bool(fr.get("restored")),
                        "focused": bool(fr.get("focused")),
                        "detail": fr.get("detail", ""),
                    }
                )
            focused = sum(1 for item in agents_out if item["focused"])
            restored_count = sum(1 for item in agents_out if item["restored"])
            errors = list(report.get("errors") or [])
            # 多智能体分屏时只有主窗口持有前台焦点，其余窗口恢复可见即可
            ok = bool(agents_out) and restored_count == len(agents_out) and bool(agents_out[0]["focused"]) and not errors
            if ok:
                message = f"联动测试通过：已收起 {report.get('minimized_count', 0)} 个娱乐窗口，恢复了 {len(agents_out)} 个智能体窗口并置前"
            elif restored_count:
                message = f"部分通过：{restored_count}/{len(agents_out)} 个智能体窗口已恢复，主窗口置前={bool(agents_out[0]['focused'])}；请查看下面明细"
            else:
                message = "智能体窗口未成功置前；请查看明细和运行日志"
            return {
                "ok": ok,
                "partial": (not ok) and bool(restored_count or focused or report.get("minimized_count")),
                "count": len(agents_out),
                "focused_count": focused,
                "message": message,
                "agents": agents_out,
                "minimized_count": report.get("minimized_count", 0),
                "actions": report.get("actions", []),
                "errors": errors,
            }
        except Exception as exc:  # noqa: BLE001
            log.exception("主页测试通知失败")
            return {"ok": False, "error": f"测试通知执行失败: {exc}", "count": 0}
        finally:
            self._io_lock.release()

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            sessions = self.sessions()
            done = [s for s in sessions if s["state"] == "done"]
            pending = [s for s in sessions if s["state"] == "pending"]
        return {
            "hitl_mode": "strong_only" if self.config.signal.weak_requires_confirm and not self.config.behavior.auto_confirm_weak else "auto_accept_weak",
            "port": self.http.port,
            "uptime_s": int(time.time() - self._started_at),
            "bind_error": self.http.error,
            "sessions": sessions,
            "done_count": len(done),
            "pending_count": len(pending),
        }

    # ------------------------------------------------------------ 窗口解析
    def _remember_window(self, agent_id: str) -> None:
        try:
            window = self.resolve_window(agent_id)
            if window is not None:
                self._last_hwnd[agent_id] = window.hwnd
        except Exception:  # noqa: BLE001
            pass

    def resolve_window(self, agent_id: str) -> WindowInfo | None:
        """把一个 agent_id 解析成真实窗口。

        顺序：进程+标题都命中 → 只按进程命中（标题写错也能用）→ 上次记住的窗口。
        注意：**最小化的窗口也算候选**——用户正在刷抖音时智能体窗口通常是收起的，
        旧实现把 iconic 窗口排除掉，于是永远「找不到窗口」、也就不会弹出来。
        """
        rule = next((a for a in self.config.agents if a.id == agent_id), None)
        own = _own_exe()
        windows = [
            w
            for w in enumerate_windows()
            if w.visible and w.exe_name.lower() != own
        ]
        found: list[WindowInfo] = []
        if rule is not None:
            found = [w for w in windows if matches(rule, w)]
            if not found:
                patterns = _process_list(rule)
                if patterns:
                    found = [w for w in windows if _process_hit(patterns, w.exe_name)]
        if found:
            def rank(w: WindowInfo) -> tuple:
                restore_rect = win_svc.window_restore_rect(w.hwnd) or w.rect
                area = (restore_rect.width * restore_rect.height) if restore_rect else 0
                return (
                    1 if matches(rule, w) else 0,
                    1 if w.class_name == "Chrome_WidgetWin_1" else 0,
                    area,
                    1 if not w.iconic else 0,
                )
            best = max(
                found,
                key=rank,
            )
            self._last_hwnd[agent_id] = best.hwnd
            return best

        # 回退：上次记住的窗口仍然有效（即使它现在是最小化的）
        hwnd = self._last_hwnd.get(agent_id)
        if hwnd and win_svc.exists(hwnd):
            for window in windows:
                if window.hwnd == hwnd:
                    return window
        return None

    # ------------------------------------------------------------ 内部
    def _on_action(self, report: dict[str, Any]) -> None:
        errors = report.get("errors") or []
        if errors:
            self.last_error = "; ".join(str(e) for e in errors)[:300]
        self._notify()

    def _notify(self) -> None:
        if self._on_change is not None:
            try:
                self._on_change()
            except Exception:  # noqa: BLE001
                pass

    # ------------------------------------------------------------ 调试辅助
    def demo(self, kind: str = "done", summary: str = "演示事件：AI 已完成任务") -> dict[str, Any]:
        """右键菜单「发送测试通知」使用：对配置里所有智能体各发一个强信号事件。

        返回值把每个智能体触发了什么动作都摊开，界面直接展示——用户点完能看见
        「娱乐 App 收起几个 / 找到几个智能体窗口 / 失败原因」，而不是一个黑盒。
        """
        results: list[dict[str, Any]] = []
        for agent in self.config.agents:
            event = TaskEvent(
                source="manual",
                agent_id=agent.id,
                kind=kind,
                session_id="demo",
                summary=summary,
            )
            try:
                outcome = self.handle(event)
            except Exception as exc:  # noqa: BLE001
                log.exception("演示事件处理失败: %s", exc)
                outcome = {"transition": "error", "actions": [], "errors": [str(exc)]}
            results.append({"agent_id": agent.id, "display": agent.name, **outcome})
        detail = demo_diagnostics(self.config, results)
        return {"ok": True, "count": len(results), "agents": results, "diagnostics": detail}


def demo_diagnostics(config: Any, results: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """测试通知后给用户看的「为什么没动静」诊断。"""
    from .core.matching import is_protected, matches as rule_matches
    from .services.windows import enumerate_windows

    visible = [w for w in enumerate_windows() if w.visible and w.title.strip() and not is_protected(w)]
    presets = config.selected_apps()
    hits: list[str] = []
    for preset in presets:
        found = [w for w in visible if rule_matches(preset, w)]
        hits.append(f"{preset.name}:{len(found)}")
    agent_hits: list[str] = []
    for agent in config.agents:
        found = [w for w in visible if rule_matches(agent, w)]
        agent_hits.append(f"{agent.name}:{len(found)}")
    sample = [f"{w.exe_name} — {w.title[:36]}" for w in visible[:12]]
    return {
        "entertainment_hits": hits,
        "agent_hits": agent_hits,
        "visible_windows": len(visible),
        "sample_windows": sample,
        "minimize_on_complete": bool(config.behavior.minimize_on_complete),
        "focus_on_complete": bool(config.behavior.focus_on_complete),
    }


def now_text() -> str:
    return datetime.now().strftime("%H:%M:%S")
