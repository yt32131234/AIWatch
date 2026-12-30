"""窗口匹配规则测试。"""

from __future__ import annotations

from aiwatch.core.matching import is_protected, matches
from aiwatch.core.models import Rect, WindowInfo


def _window(exe: str = "douyin.exe", cls: str = "Chrome_WidgetWin_1", title: str = "抖音", pid: int = 1234) -> WindowInfo:
    return WindowInfo(
        hwnd=1,
        pid=pid,
        exe_name=exe,
        class_name=cls,
        title=title,
        rect=Rect(0, 0, 1280, 720),
        visible=True,
        iconic=False,
    )


DOUYIN_RULE = {"process": ["douyin.exe"], "class_re": ".+", "title_re": "(抖音|Douyin)"}


def test_matches_exact_process_and_title():
    assert matches(DOUYIN_RULE, _window())


def test_process_matching_is_case_insensitive():
    assert matches({"process": ["DouYin.EXE"]}, _window(exe="douyin.exe"))


def test_rejects_other_process():
    assert not matches(DOUYIN_RULE, _window(exe="chrome.exe", title="抖音"))


def test_title_regex_filters_browser_tabs():
    rule = {"process": ["chrome.exe"], "title_re": "哔哩哔哩"}
    assert matches(rule, _window(exe="chrome.exe", title="哔哩哔哩 - Google Chrome"))
    assert not matches(rule, _window(exe="chrome.exe", title="GitHub - Google Chrome"))


def test_empty_process_list_means_any_process():
    assert matches({"process": [], "title_re": "微信"}, _window(exe="weixin.exe", title="微信"))


def test_broken_regex_does_not_raise():
    assert not matches({"process": ["douyin.exe"], "title_re": "(["}, _window())


def test_protected_classes():
    assert is_protected(_window(exe="explorer.exe", cls="Shell_TrayWnd", title=""))
    assert is_protected(_window(exe="explorer.exe", cls="Progman", title="Program Manager"))
    assert not is_protected(_window())
    assert is_protected(_window(pid=4))
