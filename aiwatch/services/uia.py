"""UIA 两态采样：用 Windows 无障碍树判断智能体「还在生成」还是「等你输入」。

这是**弱信号**：拿不到就返回 busy=None，绝不当成「已完成」。
真值来源永远优先是 hook / 手动热键；采样只是给 Trae、ChatGPT 网页这类
没有钩子的客户端一个尽力而为的自动化。
"""

from __future__ import annotations

import logging
import time
from typing import Any

log = logging.getLogger(__name__)

#: 生成中时界面上会出现的字（子串匹配，大小写无关）
BUSY_HINTS = (
    "停止生成",
    "停止响应",
    "停止回答",
    "生成中",
    "正在生成",
    "取消生成",
    "stop generating",
    "stop responding",
    "stop streaming",
    "generating",
    "thinking",
)
#: 空闲等待输入时才会出现的字
IDLE_HINTS = (
    "发送",
    "send message",
    "send a message",
    "输入消息",
    "回复",
    "ask a follow-up",
    "新对话",
    "开始新对话",
)

_STATE: dict[str, Any] = {"mod": None, "available": None, "error": ""}


def _ensure_import() -> Any | None:
    if _STATE["mod"] is not None:
        return _STATE["mod"]
    if _STATE["available"] is False:
        return None
    try:
        import uiautomation as auto  # type: ignore

        _STATE["mod"] = auto
        _STATE["available"] = True
        return auto
    except Exception as exc:  # noqa: BLE001 - comtypes 缓存目录只读等
        _STATE["available"] = False
        _STATE["error"] = f"{type(exc).__name__}: {exc}"
        log.warning("UIA 不可用，采样功能关闭：%s", _STATE["error"])
        return None


def info() -> dict[str, Any]:
    """给设置页/自检用的可用性报告（不触发真正采样）。"""
    return {"available": _STATE["available"], "error": _STATE["error"]}


def _walk_texts(auto: Any, hwnd: int, limit: int = 400, max_depth: int = 12) -> list[str]:
    root = auto.ControlFromHandle(hwnd)
    if root is None:
        return []
    texts: list[str] = []

    def walk(node: Any, depth: int) -> None:
        if depth > max_depth or len(texts) >= limit:
            return
        try:
            name = node.Name
            if name:
                texts.append(str(name))
        except Exception:  # noqa: BLE001 - 树节点随时可能消失
            pass
        try:
            children = node.GetChildren()
        except Exception:  # noqa: BLE001
            return
        for child in children:
            walk(child, depth + 1)

    walk(root, 0)
    return texts


def sample(hwnd: int) -> dict[str, Any]:
    """采样一个窗口：busy=True 生成中 / False 等待输入 / None 看不出来。"""
    auto = _ensure_import()
    if auto is None:
        return {"ok": False, "busy": None, "signals": [], "error": _STATE["error"]}
    started = time.monotonic()
    try:
        texts = _walk_texts(auto, hwnd)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "busy": None, "signals": [], "error": f"{type(exc).__name__}: {exc}"}
    blob = "\n".join(texts).lower()
    busy_hits = [hint for hint in BUSY_HINTS if hint in blob]
    idle_hits = [hint for hint in IDLE_HINTS if hint in blob]
    if busy_hits:
        busy: bool | None = True
    elif idle_hits:
        busy = False
    else:
        busy = None
    return {
        "ok": True,
        "busy": busy,
        "signals": busy_hits + idle_hits,
        "texts": len(texts),
        "elapsed_ms": int((time.monotonic() - started) * 1000),
    }


__all__ = ["sample", "info", "BUSY_HINTS", "IDLE_HINTS"]
