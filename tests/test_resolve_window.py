"""智能体窗口解析：最小化、标题不匹配、自身进程都要正确处理。"""

from __future__ import annotations

from dataclasses import replace as dc_replace

import aiwatch.runtime as runtime_module
from aiwatch.core.config import AgentConfig, Config
from aiwatch.core.models import Rect, WindowInfo
from aiwatch.runtime import Runtime


def _win(exe: str, title: str, *, iconic: bool = False, hwnd: int = 0x1234, pid: int = 100) -> WindowInfo:
    return WindowInfo(
        hwnd=hwnd,
        pid=pid,
        exe_name=exe,
        class_name="Chrome_WidgetWin_1",
        title=title,
        rect=Rect(0, 0, 1200, 800),
        visible=True,
        iconic=iconic,
        cloaked=False,
    )


def _runtime(agent: AgentConfig) -> Runtime:
    rt = Runtime.__new__(Runtime)
    rt.config = Config(agents=[agent])
    rt._last_hwnd = {}
    return rt


def _agent(**kwargs) -> AgentConfig:
    base = AgentConfig(
        id="zcode-main",
        name="ZCode",
        process=["zcode.exe"],
        title_re="(ZCode|zcode)",
        adapter="hook",
    )
    return dc_replace(base, **kwargs)


def test_iconic_agent_window_is_still_found(monkeypatch) -> None:
    monkeypatch.setattr(runtime_module, "_own_exe", lambda: "aiwatch.exe")
    monkeypatch.setattr(
        runtime_module,
        "enumerate_windows",
        lambda: [_win("zcode.exe", "ZCode - 项目", iconic=True, hwnd=0xAA)],
    )
    window = _runtime(_agent()).resolve_window("zcode-main")
    assert window is not None and window.hwnd == 0xAA


def test_title_mismatch_falls_back_to_process(monkeypatch) -> None:
    monkeypatch.setattr(runtime_module, "_own_exe", lambda: "aiwatch.exe")
    monkeypatch.setattr(
        runtime_module,
        "enumerate_windows",
        lambda: [_win("zcode.exe", "随便什么标题", hwnd=0xBB)],
    )
    assert _runtime(_agent()).resolve_window("zcode-main").hwnd == 0xBB


def test_own_process_is_never_matched(monkeypatch) -> None:
    monkeypatch.setattr(runtime_module, "_own_exe", lambda: "aiwatch.exe")
    monkeypatch.setattr(
        runtime_module,
        "enumerate_windows",
        lambda: [_win("AIWatch.exe", "AIWatch 设置", hwnd=0xCC)],
    )
    assert _runtime(_agent(process=["aiwatch.exe"], title_re=".+")).resolve_window("zcode-main") is None


def test_prefers_visible_over_minimized(monkeypatch) -> None:
    monkeypatch.setattr(runtime_module, "_own_exe", lambda: "aiwatch.exe")
    monkeypatch.setattr(
        runtime_module,
        "enumerate_windows",
        lambda: [
            _win("zcode.exe", "ZCode 小窗", iconic=True, hwnd=0x01),
            _win("zcode.exe", "ZCode 大窗", hwnd=0x02),
        ],
    )
    assert _runtime(_agent()).resolve_window("zcode-main").hwnd == 0x02
