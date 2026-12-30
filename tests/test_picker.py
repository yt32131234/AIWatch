"""App 选择器与匹配诊断的回归测试。"""

from __future__ import annotations

from aiwatch.core.config import AgentConfig, AppPreset
from aiwatch.core.matching import matches
from aiwatch.core.models import Rect, WindowInfo
from aiwatch.ui.app_picker import (
    Candidate,
    clean_title,
    collect_candidates,
    preset_from_candidate,
    check_presets,
)


def _window(exe: str, title: str = "窗口", cls: str = "Chrome_WidgetWin_1", pid: int = 100) -> WindowInfo:
    return WindowInfo(
        hwnd=pid,
        pid=pid,
        exe_name=exe,
        class_name=cls,
        title=title,
        rect=Rect(0, 0, 800, 600),
        visible=True,
        iconic=False,
    )


def test_clean_title_strips_zero_width() -> None:
    assert clean_title("抖\u200b音\u200d pro") == "抖音 pro"
    assert clean_title("  多   空格  ") == "多 空格"


def test_preset_from_candidate_program_scope() -> None:
    candidate = Candidate(exe_name="douyin.exe", title="抖音", pid=1, hwnd=1, class_name="Chrome_WidgetWin_1", window_count=1)
    preset = preset_from_candidate(candidate)
    assert preset.selected is True
    assert preset.process == ["douyin.exe"]
    assert preset.title_re == ".+"
    assert preset.name == "douyin"


def test_preset_from_candidate_window_scope_is_exact_enough() -> None:
    candidate = Candidate(
        exe_name="msedge.exe", title="哔哩哔哩 (゜-゜)つロ 干杯~", pid=2, hwnd=2, class_name="Chrome_WidgetWin_1", window_count=3
    )
    preset = preset_from_candidate(candidate, scope="window")
    assert preset.process == ["msedge.exe"]
    assert "哔哩哔哩" in preset.title_re
    assert matches(preset, _window("msedge.exe", "哔哩哔哩 (゜-゜)つロ 干杯~"))
    assert not matches(preset, _window("msedge.exe", "别的标签页"))


def test_collect_candidates_filters_agents_and_system() -> None:
    windows = [
        _window("douyin.exe", "抖音", cls="Chrome_WidgetWin_1", pid=11),
        _window("douyin.exe", "抖音 - 直播", cls="Chrome_WidgetWin_1", pid=12),
        _window("zcode.exe", "ZCode", cls="Chrome_WidgetWin_1", pid=13),
        _window("explorer.exe", "Progman", cls="Progman", pid=14),
        _window("wechat.exe", "", cls="Chrome_WidgetWin_1", pid=15),
        _window("aiwatch.exe", "设置", cls="Chrome_WidgetWin_1", pid=16),
    ]
    agent = AgentConfig(id="zcode-main", name="ZCode", process=["zcode.exe"], title_re=".+")
    candidates = collect_candidates(agents=[agent], windows=windows)
    assert [c.exe_name for c in candidates] == ["douyin.exe"]
    assert candidates[0].window_count == 2


def test_check_presets_reports_hits_and_unmatched() -> None:
    windows = [_window("douyin.exe", "抖音"), _window("qq.exe", "QQ")]
    presets = [
        AppPreset(name="抖音", selected=True, process=["douyin.exe"], title_re=".+"),
        AppPreset(name="微信", selected=True, process=["wechat.exe"], title_re=".+"),
        AppPreset(name="没选", selected=False, process=["nope.exe"], title_re=".+"),
    ]
    outcome = check_presets(presets, windows=windows)
    assert [name for name, _ in outcome["hits"]] == ["抖音"]
    assert [item.name for item in outcome["unmatched"]] == ["微信"]


def test_process_wildcard_matching() -> None:
    window = _window("msedge.exe", "标签页")
    assert matches({"process": ["*.exe"]}, window)
    assert matches({"process": ["msedge"]}, window)
    assert matches({"process": ["ms*"]}, window)
    assert not matches({"process": ["chrome.exe"]}, window)
