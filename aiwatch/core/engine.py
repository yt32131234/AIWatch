"""动作规划：转换 → 动作集合（不执行，只决定做什么）。"""

from __future__ import annotations

from typing import Any

from .config import Config
from .constants import SPEECH_TEXT_MULTI, SPEECH_TEXT_SINGLE
from .models import ActionPlan, Transition, TransitionKind


def plan(
    transition: Transition,
    config: Config,
    *,
    agent_display: str = "",
    done_count: int = 1,
) -> ActionPlan:
    """根据一次转换决定动作。

    agent_display 用于拼播报/消息文本；done_count 决定「单数/多数」播报句式。
    """
    if transition.kind is TransitionKind.NOOP:
        return ActionPlan(reason=transition.reason)

    if transition.kind is TransitionKind.START:
        return ActionPlan(reason=transition.reason)

    behavior = config.behavior
    speech = config.speech
    qq = config.qq

    if transition.kind is TransitionKind.ASK_CONFIRM:
        speak = None
        if speech.enabled and speech.speak_on_pending:
            speak = _speech_text(speech, agent_display, done_count)
        return ActionPlan(
            minimize_apps=False,
            layout=False,
            focus_agents=False,
            speak_text=speak,
            notify_qq=False,
            show_hud=True,
            HUD_level="info",
            agent_ids=(transition.agent_id,),
            reason=transition.reason or "弱信号待确认",
        )

    # ---- COMPLETE
    speak = _speech_text(speech, agent_display, done_count)
    return ActionPlan(
        minimize_apps=bool(behavior.minimize_on_complete),
        layout=True,
        focus_agents=bool(behavior.focus_on_complete),
        speak_text=speak,
        notify_qq=bool(qq.enabled),
        show_hud=True,
        HUD_level="alert",
        agent_ids=(transition.agent_id,),
        reason=transition.reason or "任务完成",
    )


def _speech_text(speech: Any, agent_display: str, done_count: int) -> str | None:
    if not speech.enabled:
        return None
    name = (agent_display or "AI").strip()
    if done_count <= 1:
        template = (getattr(speech, "speech_text", "") or "").strip() or SPEECH_TEXT_SINGLE
        values = {"agent": name, "n": done_count}
    else:
        template = (getattr(speech, "speech_text_multi", "") or "").strip() or SPEECH_TEXT_MULTI
        values = {"agent": name, "n": done_count}
    try:
        return template.format(**values)
    except (KeyError, IndexError, ValueError):
        return template


def build_test_plan(
    config: Config,
    agent_ids: tuple[str, ...],
    *,
    speech_text: str | None = None,
) -> ActionPlan:
    """构造一次真实桌面联动测试：不经过会话状态机，不发 QQ/微信。"""
    behavior = config.behavior
    text = speech_text
    if text is None and config.speech.enabled:
        text = "AIWatch 测试通知，正在恢复并置前智能体窗口。"
    return ActionPlan(
        minimize_apps=bool(behavior.minimize_on_complete),
        layout=bool(agent_ids),
        focus_agents=bool(behavior.focus_on_complete and agent_ids),
        speak_text=text,
        notify_qq=False,
        show_hud=True,
        HUD_level="info",
        agent_ids=agent_ids,
        reason="test_notification",
    )
