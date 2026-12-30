"""状态机测试：强/弱信号、去重、人工确认。"""

from __future__ import annotations

from aiwatch.core.models import AgentSession, SessionState, TaskEvent, TransitionKind
from aiwatch.core.state import confirm, reduce_event, reject


def _event(kind: str, source: str = "hook", agent: str = "trae", session: str = "s1", summary: str = "") -> TaskEvent:
    return TaskEvent(source=source, agent_id=agent, kind=kind, session_id=session, summary=summary)


def test_strong_done_flow():
    session = AgentSession(agent_id="trae", session_id="s1")
    assert reduce_event(session, _event("start"), now=1.0).kind is TransitionKind.START
    assert session.state is SessionState.BUSY
    assert session.turn_no == 1
    done = reduce_event(session, _event("done"), now=5.0)
    assert done.kind is TransitionKind.COMPLETE
    assert session.state is SessionState.DONE
    assert session.latched_turn == 1


def test_duplicate_done_same_turn_is_noop():
    session = AgentSession(agent_id="trae", session_id="s1")
    reduce_event(session, _event("start"), now=1.0)
    reduce_event(session, _event("done"), now=5.0)
    again = reduce_event(session, _event("done"), now=6.0)
    assert again.kind is TransitionKind.NOOP


def test_new_turn_resets_latch():
    session = AgentSession(agent_id="trae", session_id="s1")
    reduce_event(session, _event("start"), now=1.0)
    reduce_event(session, _event("done"), now=5.0)
    reduce_event(session, _event("start"), now=10.0)
    assert session.turn_no == 2
    assert reduce_event(session, _event("done"), now=20.0).kind is TransitionKind.COMPLETE


def test_weak_done_requires_confirm_then_confirm_completes():
    session = AgentSession(agent_id="trae", session_id="s1")
    reduce_event(session, _event("start", source="hook"), now=1.0)
    ask = reduce_event(session, _event("done", source="uia"), now=5.0)
    assert ask.kind is TransitionKind.ASK_CONFIRM
    assert session.state is SessionState.PENDING
    done = confirm(session, now=8.0)
    assert done.kind is TransitionKind.COMPLETE
    assert session.state is SessionState.DONE


def test_progress_cancels_pending():
    session = AgentSession(agent_id="trae", session_id="s1")
    reduce_event(session, _event("start"), now=1.0)
    reduce_event(session, _event("done", source="uia"), now=5.0)
    reduce_event(session, _event("progress"), now=6.0)
    assert session.state is SessionState.BUSY


def test_reject_returns_to_busy():
    session = AgentSession(agent_id="trae", session_id="s1")
    reduce_event(session, _event("start"), now=1.0)
    reduce_event(session, _event("done", source="uia"), now=5.0)
    assert reject(session, now=6.0).kind is TransitionKind.START
    assert session.state is SessionState.BUSY


def test_unknown_source_and_kind_are_noop():
    session = AgentSession(agent_id="trae", session_id="s1")
    assert reduce_event(session, _event("done", source="hacker"), now=1.0).kind is TransitionKind.NOOP
    assert reduce_event(session, _event("bogus"), now=1.0).kind is TransitionKind.NOOP
    assert session.state is SessionState.IDLE


def test_progress_without_start_implies_start():
    session = AgentSession(agent_id="dsh", session_id="s2")
    trans = reduce_event(session, _event("progress", agent="dsh"), now=1.0)
    assert trans.kind is TransitionKind.START
    assert session.turn_no == 1


def test_bare_done_from_idle_counts_as_new_turn():
    session = AgentSession(agent_id="zcode", session_id="s3")
    done = reduce_event(session, _event("done", agent="zcode"), now=1.0)
    assert done.kind is TransitionKind.COMPLETE
    assert session.state is SessionState.DONE
    assert session.turn_no == 1
    assert session.latched_turn == 1


def test_bare_done_after_window_starts_next_turn():
    session = AgentSession(agent_id="zcode", session_id="s3")
    reduce_event(session, _event("done", agent="zcode"), now=1.0)
    session.last_action_kind = "complete"
    session.last_action_at = 1.0
    again = reduce_event(session, _event("done", agent="zcode"), now=3600.0)
    assert again.kind is TransitionKind.COMPLETE
    assert session.turn_no == 2
    assert session.latched_turn == 2


def test_bare_done_within_window_is_still_deduped():
    session = AgentSession(agent_id="zcode", session_id="s3")
    reduce_event(session, _event("done", agent="zcode"), now=1.0)
    session.last_action_kind = "complete"
    session.last_action_at = 1.0
    again = reduce_event(session, _event("done", agent="zcode"), now=3.0)
    assert again.kind is TransitionKind.NOOP
    assert session.turn_no == 1
