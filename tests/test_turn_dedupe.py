"""真实 Hook 场景的轮次幂等：start+done 只完成一次，迟到 start 不复活。"""
from __future__ import annotations

from aiwatch.core.models import AgentSession, SessionState, TaskEvent, TransitionKind
from aiwatch.core.state import reduce_event, confirm
from aiwatch.services.store import Store


def test_turn_id_done_once_and_late_start_ignored():
    s = AgentSession(agent_id="dsh-main", session_id="s1")
    start = TaskEvent(source="hook", agent_id="dsh-main", kind="start", session_id="s1", turn_id="t1")
    done = TaskEvent(source="hook", agent_id="dsh-main", kind="done", session_id="s1", turn_id="t1")
    assert reduce_event(s, start).kind is TransitionKind.START
    assert reduce_event(s, done).kind is TransitionKind.COMPLETE
    assert s.turn_no == 1
    assert reduce_event(s, done).kind is TransitionKind.NOOP
    assert reduce_event(s, start).kind is TransitionKind.NOOP
    assert s.state is SessionState.DONE


def test_two_turns_with_ids_each_complete():
    s = AgentSession(agent_id="dsh-main", session_id="s1")
    for index, tid in enumerate(("t1", "t2"), 1):
        t = TaskEvent(source="hook", agent_id="dsh-main", kind="done", session_id="s1", turn_id=tid)
        assert reduce_event(s, t).kind is TransitionKind.COMPLETE
        assert s.turn_no == index


def test_store_dedupe_survives_reopen(tmp_path):
    db = tmp_path / "a.db"
    st = Store(db).open()
    assert not st.turn_was_processed("dsh-main", "s1", "t1", "done")
    st.mark_turn_processed("dsh-main", "s1", "t1", "done")
    st.close()
    st2 = Store(db).open()
    assert st2.turn_was_processed("dsh-main", "s1", "t1", "done")
    assert not st2.turn_was_processed("dsh-main", "s1", "t2", "done")
    st2.close()
