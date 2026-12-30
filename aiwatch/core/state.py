"""会话状态机：纯逻辑，输入任务事件，输出转换。

状态：idle → busy → pending_confirm → done
- 强信号 done 直接 done（本轮只触发一次，靠 latched_turn 去重）
- 弱信号 done 先 pending_confirm，等人工确认（热键/界面）才 done
- pending_confirm 期间若又出现 progress，说明任务没完，退回 busy
"""

from __future__ import annotations

import logging
import time

from .constants import DEDUPE_WINDOW_S, STRONG_SOURCES, WEAK_SOURCES
from .models import AgentSession, SessionState, TaskEvent, Transition, TransitionKind

log = logging.getLogger(__name__)


def reduce_event(
    session: AgentSession,
    event: TaskEvent,
    now: float | None = None,
    weak_requires_confirm: bool = True,
) -> Transition:
    """把事件作用到 session 上，返回本次转换（session 原地更新）。"""
    clock = time.monotonic() if now is None else now
    kind = event.kind
    source = event.source

    if kind not in ("start", "progress", "done"):
        return Transition(TransitionKind.NOOP, session.agent_id, session.session_id, f"未知事件类型 {kind!r}", clock)

    if source not in STRONG_SOURCES and source not in WEAK_SOURCES:
        return Transition(TransitionKind.NOOP, session.agent_id, session.session_id, f"未知信号源 {source!r}", clock)

    turn_id = (event.turn_id or "").strip()
    if turn_id:
        if turn_id in session.completed_turn_ids:
            return Transition(TransitionKind.NOOP, session.agent_id, session.session_id, f"轮次 {turn_id} 已完成，忽略重复/迟到事件", clock)
        if kind == "start":
            if session.last_turn_id == turn_id and session.state is SessionState.BUSY:
                return Transition(TransitionKind.NOOP, session.agent_id, session.session_id, "同一轮次 start 重复", clock)
            session.turn_no += 1
            session.last_turn_id = turn_id
            session.state = SessionState.BUSY
            session.started_at = clock
            session.last_event_at = clock
            session.last_source = source
            session.summary = event.summary[:500]
            return Transition(TransitionKind.START, session.agent_id, session.session_id, f"轮次 {turn_id} 开始", clock)
        if kind == "progress":
            if session.last_turn_id != turn_id:
                session.turn_no += 1
                session.last_turn_id = turn_id
                session.started_at = clock
            session.state = SessionState.BUSY
            session.last_event_at = clock
            session.last_source = source
            return Transition(TransitionKind.START, session.agent_id, session.session_id, f"轮次 {turn_id} 进度", clock)
        # done：同一轮次只处理一次；新 turn_id 生成新轮次
        if session.last_turn_id != turn_id:
            session.turn_no += 1
            session.last_turn_id = turn_id

    if kind == "start":
        session.turn_no += 1
        session.state = SessionState.BUSY
        session.started_at = clock
        session.last_event_at = clock
        session.last_source = source
        session.summary = event.summary[:500]
        return Transition(TransitionKind.START, session.agent_id, session.session_id, "任务开始", clock)

    if kind == "progress":
        if session.state is SessionState.IDLE:
            session.turn_no += 1
            session.started_at = clock
        if session.state is SessionState.PENDING:
            log.info("%s 在待确认状态下又出现进度，退回执行中", session.agent_id)
        if session.state is not SessionState.BUSY:
            session.state = SessionState.BUSY
            session.last_event_at = clock
            session.last_source = source
            return Transition(TransitionKind.START, session.agent_id, session.session_id, "进度事件激活会话", clock)
        session.last_event_at = clock
        session.last_source = source
        return Transition(TransitionKind.NOOP, session.agent_id, session.session_id, "进度更新", clock)

    # ---- kind == "done"
    if session.state is SessionState.IDLE and not turn_id:
        # 裸 done（例如 ZCode Stop 钩子只报完成、没有 start）：它本身就代表一轮
        session.turn_no += 1

    if session.latched_turn == session.turn_no and session.state is SessionState.DONE:
        anchor = session.last_action_at or session.last_event_at
        recent = bool(anchor) and (clock - anchor) < DEDUPE_WINDOW_S
        if recent:
            return Transition(TransitionKind.NOOP, session.agent_id, session.session_id, "本轮完成已处理，忽略重复", clock)
        # 同一会话隔了很久又来 done：上一轮早就处理过，这是下一轮
        session.turn_no += 1

    if (
        event.kind == session.last_action_kind
        and session.last_action_at
        and (clock - session.last_action_at) < DEDUPE_WINDOW_S
        and session.state is SessionState.DONE
    ):
        return Transition(TransitionKind.NOOP, session.agent_id, session.session_id, "去重窗口内重复完成", clock)

    strong = source in STRONG_SOURCES
    if not strong and not weak_requires_confirm:
        strong = True

    session.last_event_at = clock
    session.last_source = source
    if event.summary:
        session.summary = event.summary[:500]

    if strong:
        session.state = SessionState.DONE
        session.latched_turn = session.turn_no
        session.last_action_kind = event.kind
        if turn_id and turn_id not in session.completed_turn_ids:
            session.completed_turn_ids = (tuple(session.completed_turn_ids) + (turn_id,))[-64:]
        return Transition(TransitionKind.COMPLETE, session.agent_id, session.session_id, f"{source} 判定完成", clock)

    if session.state is SessionState.PENDING:
        return Transition(TransitionKind.NOOP, session.agent_id, session.session_id, "已待确认，等待人工", clock)

    session.state = SessionState.PENDING
    return Transition(TransitionKind.ASK_CONFIRM, session.agent_id, session.session_id, f"{source} 弱信号待确认", clock)


def confirm(session: AgentSession, now: float | None = None) -> Transition:
    """人工确认「确实完成了」。"""
    clock = time.monotonic() if now is None else now
    if session.state is not SessionState.PENDING:
        return Transition(TransitionKind.NOOP, session.agent_id, session.session_id, "当前不在待确认状态", clock)
    session.state = SessionState.DONE
    session.latched_turn = session.turn_no
    session.last_action_kind = "done"
    if session.last_turn_id and session.last_turn_id not in session.completed_turn_ids:
        session.completed_turn_ids = (tuple(session.completed_turn_ids) + (session.last_turn_id,))[-64:]
    return Transition(TransitionKind.COMPLETE, session.agent_id, session.session_id, "人工确认完成", clock)


def reject(session: AgentSession, now: float | None = None) -> Transition:
    """人工否定「其实没完成」，退回执行中。"""
    clock = time.monotonic() if now is None else now
    if session.state is not SessionState.PENDING:
        return Transition(TransitionKind.NOOP, session.agent_id, session.session_id, "当前不在待确认状态", clock)
    session.state = SessionState.BUSY
    return Transition(TransitionKind.START, session.agent_id, session.session_id, "人工否定完成", clock)
