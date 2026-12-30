"""领域数据模型：几何、事件、会话状态、转换、动作计划。

本模块是纯数据与枚举，不导入 Tk/Win32/requests（分层硬约束）。
"""

from __future__ import annotations

import time
from dataclasses import dataclass, replace
from enum import Enum
from typing import Any, Optional


# --------------------------------------------------------------------- 几何
@dataclass(frozen=True, slots=True)
class Rect:
    """以像素为单位的屏幕矩形（右下开区间）。"""

    left: int
    top: int
    right: int
    bottom: int

    def __post_init__(self) -> None:
        if self.right < self.left or self.bottom < self.top:
            raise ValueError(f"非法矩形: {self!r}")

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top

    def as_tuple(self) -> tuple[int, int, int, int]:
        return (self.left, self.top, self.right, self.bottom)

    @classmethod
    def from_tuple(cls, value: tuple[int, int, int, int]) -> "Rect":
        left, top, right, bottom = value
        return cls(int(left), int(top), int(right), int(bottom))

    def clamp_into(self, outer: "Rect") -> "Rect":
        """把自己夹进 outer，越界时保持尺寸并平移回来。"""
        width = min(self.width, outer.width)
        height = min(self.height, outer.height)
        left = min(max(self.left, outer.left), outer.right - width)
        top = min(max(self.top, outer.top), outer.bottom - height)
        return Rect(left, top, left + width, top + height)


# --------------------------------------------------------------------- 事件
class SessionState(str, Enum):
    IDLE = "idle"
    BUSY = "busy"
    PENDING = "pending_confirm"
    DONE = "done"

    @property
    def label(self) -> str:
        return {"idle": "空闲", "busy": "执行中", "pending_confirm": "待确认", "done": "已完成"}[self.value]


@dataclass(frozen=True, slots=True)
class TaskEvent:
    """适配器产出的统一内部事件。"""

    source: str
    agent_id: str
    kind: str
    session_id: str = ""
    summary: str = ""
    ts: float = 0.0
    turn_id: Optional[str] = None

    @classmethod
    def from_payload(cls, payload: dict[str, Any], now: Optional[float] = None) -> "TaskEvent":
        return cls(
            source=str(payload.get("source", "")).strip(),
            agent_id=str(payload.get("agent_id", "")).strip(),
            kind=str(payload.get("kind", "")).strip(),
            session_id=str(payload.get("session_id", "") or "").strip(),
            summary=str(payload.get("summary", "") or "")[:2000],
            ts=float(payload.get("ts") or (now if now is not None else time.time())),
            turn_id=(str(payload["turn_id"]) if payload.get("turn_id") is not None else None),
        )

    def as_payload(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "agent_id": self.agent_id,
            "kind": self.kind,
            "session_id": self.session_id,
            "summary": self.summary,
            "ts": self.ts,
            "turn_id": self.turn_id,
        }


# --------------------------------------------------------------------- 状态机
class TransitionKind(str, Enum):
    NOOP = "noop"
    START = "start"
    ASK_CONFIRM = "ask_confirm"
    COMPLETE = "complete"


@dataclass(frozen=True, slots=True)
class Transition:
    kind: TransitionKind
    agent_id: str
    session_id: str = ""
    reason: str = ""
    at: float = 0.0

    @property
    def is_actionable(self) -> bool:
        return self.kind in (TransitionKind.ASK_CONFIRM, TransitionKind.COMPLETE)


@dataclass(slots=True)
class AgentSession:
    agent_id: str
    session_id: str = ""
    state: SessionState = SessionState.IDLE
    turn_no: int = 0
    started_at: float = 0.0
    last_event_at: float = 0.0
    last_source: str = ""
    latched_turn: int = -1
    last_action_kind: str = ""
    last_action_at: float = 0.0
    hwnd: int = 0
    summary: str = ""
    last_turn_id: str = ""
    completed_turn_ids: tuple[str, ...] = ()

    def copy(self) -> "AgentSession":
        return replace(self)

    @property
    def key(self) -> tuple[str, str]:
        return (self.agent_id, self.session_id)


# --------------------------------------------------------------------- 动作计划
@dataclass(frozen=True, slots=True)
class ActionPlan:
    """一次可执行动作集合；由 engine 计算，由 runtime 执行。"""

    minimize_apps: bool = False
    layout: bool = False
    focus_agents: bool = False
    speak_text: Optional[str] = None
    notify_qq: bool = False
    show_hud: bool = False
    HUD_level: str = "info"  # info / alert
    agent_ids: tuple[str, ...] = ()
    reason: str = ""

    def is_empty(self) -> bool:
        return not (
            self.minimize_apps
            or self.layout
            or self.focus_agents
            or self.speak_text
            or self.notify_qq
            or self.show_hud
        )


@dataclass(frozen=True, slots=True)
class WindowInfo:
    """一次窗口枚举的不可变快照。"""

    hwnd: int
    pid: int
    exe_name: str
    class_name: str
    title: str
    rect: Optional[Rect]
    visible: bool
    iconic: bool
    cloaked: bool = False

    @property
    def identity(self) -> tuple[int, str, str]:
        return (self.hwnd, self.pid, self.class_name)
