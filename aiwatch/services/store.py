"""SQLite 持久化：事件历史 + 崩溃恢复快照。

- 单文件 WAL，写入失败只记日志不抛出（持久化不能拖垮主流程）；
- 历史用于界面「最近事件」和事后追因；恢复快照用于崩溃后还原被最小化的窗口。
"""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Iterable

from ..core.constants import HISTORY_DEFAULT_DAYS

log = logging.getLogger(__name__)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    agent_id TEXT NOT NULL,
    session_id TEXT,
    source TEXT,
    kind TEXT,
    transition TEXT,
    summary TEXT
);
CREATE TABLE IF NOT EXISTS recovery (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    ts REAL NOT NULL,
    payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts);
CREATE TABLE IF NOT EXISTS processed_turns (
    agent_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    turn_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    ts REAL NOT NULL,
    PRIMARY KEY (agent_id, session_id, turn_id, kind)
);
"""


class Store:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._lock = threading.Lock()
        self._conn: sqlite3.Connection | None = None

    # ------------------------------------------------------------ 生命周期
    def open(self) -> "Store":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            conn = sqlite3.connect(str(self.path), check_same_thread=False, timeout=5.0)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.executescript(_SCHEMA)
            conn.commit()
            self._conn = conn
        except sqlite3.Error as exc:
            log.error("打开数据库失败，历史与恢复功能降级: %s", exc)
            self._conn = None
        return self

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                try:
                    self._conn.close()
                except sqlite3.Error:
                    pass
                self._conn = None

    # ------------------------------------------------------------ 事件
    def record_event(
        self,
        *,
        agent_id: str,
        session_id: str,
        source: str,
        kind: str,
        transition: str,
        summary: str,
        store_summaries: bool = True,
    ) -> None:
        conn = self._conn
        if conn is None:
            return
        text = summary[:256] if store_summaries else ""
        with self._lock:
            try:
                conn.execute(
                    "INSERT INTO events (ts, agent_id, session_id, source, kind, transition, summary)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (time.time(), agent_id, session_id, source, kind, transition, text),
                )
                conn.commit()
            except sqlite3.Error as exc:
                log.warning("写事件历史失败: %s", exc)

    def recent_events(self, limit: int = 100) -> list[dict[str, Any]]:
        conn = self._conn
        if conn is None:
            return []
        with self._lock:
            try:
                rows = conn.execute(
                    "SELECT ts, agent_id, source, kind, transition, summary FROM events"
                    " ORDER BY id DESC LIMIT ?",
                    (int(limit),),
                ).fetchall()
            except sqlite3.Error as exc:
                log.warning("读事件历史失败: %s", exc)
                return []
        return [
            {"ts": row[0], "agent_id": row[1], "source": row[2], "kind": row[3], "transition": row[4], "summary": row[5]}
            for row in rows
        ]

    def prune(self, days: int = HISTORY_DEFAULT_DAYS) -> int:
        conn = self._conn
        if conn is None or days <= 0:
            return 0
        cutoff = time.time() - days * 86400
        with self._lock:
            try:
                cursor = conn.execute("DELETE FROM events WHERE ts < ?", (cutoff,))
                conn.commit()
                return cursor.rowcount or 0
            except sqlite3.Error as exc:
                log.warning("清理历史失败: %s", exc)
                return 0

    # ------------------------------------------------------------ 轮次幂等
    def turn_was_processed(self, agent_id: str, session_id: str, turn_id: str, kind: str) -> bool:
        conn = self._conn
        if conn is None or not turn_id:
            return False
        with self._lock:
            try:
                row = conn.execute(
                    "SELECT 1 FROM processed_turns WHERE agent_id=? AND session_id=? AND turn_id=? AND kind=?",
                    (agent_id, session_id, turn_id, kind),
                ).fetchone()
                return row is not None
            except sqlite3.Error:
                return False

    def mark_turn_processed(self, agent_id: str, session_id: str, turn_id: str, kind: str) -> None:
        conn = self._conn
        if conn is None or not turn_id:
            return
        with self._lock:
            try:
                conn.execute(
                    "INSERT OR REPLACE INTO processed_turns (agent_id, session_id, turn_id, kind, ts) VALUES (?,?,?,?,?)",
                    (agent_id, session_id, turn_id, kind, time.time()),
                )
                conn.commit()
            except sqlite3.Error as exc:
                log.warning("写轮次幂等记录失败: %s", exc)

    # ------------------------------------------------------------ 恢复快照
    def save_recovery(self, payload: dict[str, Any]) -> None:
        conn = self._conn
        if conn is None:
            return
        text = json.dumps(payload, ensure_ascii=False)
        with self._lock:
            try:
                conn.execute(
                    "INSERT INTO recovery (id, ts, payload) VALUES (1, ?, ?)"
                    " ON CONFLICT(id) DO UPDATE SET ts=excluded.ts, payload=excluded.payload",
                    (time.time(), text),
                )
                conn.commit()
            except sqlite3.Error as exc:
                log.warning("写恢复快照失败: %s", exc)

    def load_recovery(self) -> dict[str, Any] | None:
        conn = self._conn
        if conn is None:
            return None
        with self._lock:
            try:
                row = conn.execute("SELECT ts, payload FROM recovery WHERE id = 1").fetchone()
            except sqlite3.Error as exc:
                log.warning("读恢复快照失败: %s", exc)
                return None
        if not row:
            return None
        try:
            payload = json.loads(row[1])
        except json.JSONDecodeError:
            return None
        payload["_ts"] = row[0]
        return payload

    def clear_recovery(self) -> None:
        conn = self._conn
        if conn is None:
            return
        with self._lock:
            try:
                conn.execute("DELETE FROM recovery WHERE id = 1")
                conn.commit()
            except sqlite3.Error:
                pass


def snapshot_from_records(records: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """把窗口快照记录折成可入库结构。"""
    return {"windows": list(records), "ts": time.time()}
