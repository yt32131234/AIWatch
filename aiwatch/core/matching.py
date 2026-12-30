"""娱乐 App / 智能体的窗口匹配规则。

规则形状（与 config.schema.json 一致）：
    {"process": ["douyin.exe"], "class_re": ".+", "title_re": "(抖音|Douyin)"}
判定为「是目标窗口」= 进程名命中 process（不区分大小写，可空=不限制）
                     AND class_name 命中 class_re
                     AND title 命中 title_re
空字符串 / 空列表 视为「不限制」。
"""

from __future__ import annotations

import re
from fnmatch import fnmatchcase
from functools import lru_cache
from typing import Any, Mapping

from .models import WindowInfo

#: 永远不参与收起/分屏的窗口类名（桌面、任务栏、输入法、系统 UI）
PROTECTED_CLASSES = frozenset(
    {
        "Progman",
        "WorkerW",
        "Shell_TrayWnd",
        "Shell_SecondaryTrayWnd",
        "NotifyIconOverflowWindow",
        "Windows.UI.Core.CoreWindow",
        "ApplicationFrameWindow",  # UWP 外壳，误收会造成白屏，单独交给 title/process 判定
    }
)


@lru_cache(maxsize=256)
def _compile(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.IGNORECASE)


def _search(pattern: str, text: str) -> bool:
    if not pattern or pattern == ".+":
        return True
    try:
        return _compile(pattern).search(text) is not None
    except re.error:
        # 用户写坏的正则不应让整个匹配流程崩掉
        return False


def _field(rule: Any, key: str) -> Any:
    """规则可以是 dict，也可以是 AgentConfig/AppPreset 这类对象。"""
    if isinstance(rule, Mapping):
        return rule.get(key)
    return getattr(rule, key, None)


def _process_list(rule: Any) -> tuple[str, ...]:
    raw = _field(rule, "process") or ()
    if isinstance(raw, str):
        raw = [raw]
    return tuple(str(item).strip().lower() for item in raw if str(item).strip())


def _process_hit(patterns: tuple[str, ...], exe_name: str) -> bool:
    """进程名命中：精确相等，或通配（`*.exe`、`chrome*`），也允许写不带 .exe 的名字。"""
    exe = exe_name.strip().lower()
    stem = exe[:-4] if exe.endswith(".exe") else exe
    for pattern in patterns:
        name = pattern[:-4] if pattern.endswith(".exe") else pattern
        if name == exe or name == stem:
            return True
        if any(ch in pattern for ch in "*?[") and (fnmatchcase(exe, pattern) or fnmatchcase(stem, pattern)):
            return True
    return False


def matches(rule: Any, window: WindowInfo) -> bool:
    """判断窗口是否符合规则（dict 或对象都行）。"""
    processes = _process_list(rule)
    if processes and not _process_hit(processes, window.exe_name):
        return False
    if not _search(str(_field(rule, "class_re") or ""), window.class_name):
        return False
    if not _search(str(_field(rule, "title_re") or ""), window.title):
        return False
    return True


def is_protected(window: WindowInfo) -> bool:
    """系统壳窗口：绝不最小化、绝不参与布局。"""
    if window.class_name in PROTECTED_CLASSES:
        return True
    if window.pid <= 4:  # System / Idle 等内核伪进程
        return True
    return False


def matches_any(rules: list[Any], window: WindowInfo) -> bool:
    return any(matches(rule, window) for rule in rules)
