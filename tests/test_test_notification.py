"""主页测试通知：真正执行窗口动作，但不是完成事件，不增加已完成计数。"""
from __future__ import annotations

from aiwatch.core.config import Config
from aiwatch.core.models import Rect, WindowInfo
from aiwatch.runtime import Runtime
from aiwatch.services.paths import Paths
from aiwatch.services.store import Store


def _rt(tmp_path):
    cfg = Config.defaults()
    for a in cfg.agents:
        a.enabled = (a.id == "dsh-main")
    p = Paths(tmp_path)
    p.ensure()
    rt = Runtime(cfg, p, Store(tmp_path / "a.db"))
    return rt


def test_test_notification_executes_real_plan_without_session(tmp_path, monkeypatch):
    rt = _rt(tmp_path)
    win = WindowInfo(1, 10, "DeepSeek Harness.exe", "Chrome_WidgetWin_1", "DSH", Rect(0, 0, 800, 600), True, True)
    monkeypatch.setattr(rt, "resolve_window", lambda aid: win if aid == "dsh-main" else None)
    seen = {}

    def execute(plan, order, count, summary=""):
        seen["plan"] = plan
        seen["order"] = list(order)
        return {
            "minimized_count": 2,
            "actions": ["minimize:2/2"],
            "errors": [],
            "focus_results": [{"hwnd": 1, "restored": True, "focused": True, "detail": "focused"}],
        }

    monkeypatch.setattr(rt.controller, "execute", execute)
    res = rt.test_notification()
    assert res["ok"] is True and res["count"] == 1 and res["focused_count"] == 1
    assert res["minimized_count"] == 2
    assert "已收起 2 个娱乐窗口" in res["message"]
    assert seen["plan"].reason == "test_notification"
    assert seen["order"] == ["dsh-main"]
    assert rt.sessions() == []
    assert rt.snapshot()["done_count"] == 0


def test_test_notification_no_agent_window_does_not_collapse(tmp_path, monkeypatch):
    rt = _rt(tmp_path)
    monkeypatch.setattr(rt, "resolve_window", lambda aid: None)
    called = []
    monkeypatch.setattr(rt.controller, "execute", lambda *a, **k: called.append(1) or {})
    res = rt.test_notification()
    assert res["ok"] is False and "没有找到" in res["error"]
    assert called == []


def test_test_notification_reports_focus_failure(tmp_path, monkeypatch):
    rt = _rt(tmp_path)
    win = WindowInfo(1, 10, "DeepSeek Harness.exe", "Chrome_WidgetWin_1", "DSH", Rect(0, 0, 800, 600), True, True)
    monkeypatch.setattr(rt, "resolve_window", lambda aid: win if aid == "dsh-main" else None)
    monkeypatch.setattr(
        rt.controller,
        "execute",
        lambda *a, **k: {
            "minimized_count": 1,
            "actions": [],
            "errors": ["智能体窗口已恢复但未置前"],
            "focus_results": [{"hwnd": 1, "restored": True, "focused": False, "detail": "restored_not_foreground"}],
        },
    )
    res = rt.test_notification()
    assert res["ok"] is False and res["partial"] is True
    assert res["agents"][0]["restored"] is True and res["agents"][0]["focused"] is False
