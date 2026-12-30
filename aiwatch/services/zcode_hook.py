"""ZCode「Stop 完成钩子」的注册/卸载。

为什么需要：ZCode（Trae 类客户端）没有开放任务完成事件给外部程序看，
但它支持 process 类型的 hooks。我们在 Stop 事件上挂一个很小的 Node 脚本，
让 ZCode 每一轮结束（等你下一条指令）时通知 AIWatch。

所有写操作都会先备份 ZCode 的 config.json，重复执行是安全的（幂等）。
"""

from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path
from typing import Any

import logging

log = logging.getLogger(__name__)

MARKER = "_aiwatch"
HOOK_SCRIPT_NAME = "aiwatch-stop.js"


def _home() -> Path:
    import os

    return Path(os.path.expanduser("~"))


def zcode_config_path() -> Path:
    """ZCode 的 hooks 配置位置（按优先级）。"""
    import os

    override = os.environ.get("ZCODE_HOME", "").strip()
    if override:
        candidate = Path(override).expanduser()
        for rel in ("cli/config.json", "config.json"):
            if (candidate / rel).exists():
                return candidate / rel
        return candidate / "cli" / "config.json"
    return _home() / ".zcode" / "cli" / "config.json"


def hook_source() -> Path:
    """仓库里（或打包后 _MEIPASS 里）的钩子脚本。"""
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        return base / "hooks" / HOOK_SCRIPT_NAME
    return Path(__file__).resolve().parents[2] / "hooks" / HOOK_SCRIPT_NAME


def find_node() -> str | None:
    """找 node.exe：PATH → 常见安装位置 → ZCode 现有钩子里用过的路径。"""
    found = shutil.which("node")
    if found:
        return found
    for candidate in (
        r"C:\Program Files\nodejs\node.exe",
        r"C:\Program Files (x86)\nodejs\node.exe",
        r"C:\Program Files\nodejs\node",
    ):
        if Path(candidate).exists():
            return candidate
    try:
        data = json.loads(zcode_config_path().read_text(encoding="utf-8"))
        text = json.dumps(data, ensure_ascii=False)
        for token in text.split('"'):
            if token.lower().endswith("node.exe") and Path(token).exists():
                return token
    except (OSError, ValueError):
        pass
    return None


def _entry(command: str, script: Path) -> dict[str, Any]:
    return {
        "type": "process",
        "command": command,
        "args": [str(script)],
        "timeout": 20,
        MARKER: True,
    }


def _strip_aiwatch(stop_list: list[Any]) -> list[Any]:
    kept: list[Any] = []
    for item in stop_list:
        if not isinstance(item, dict):
            kept.append(item)
            continue
        hooks = item.get("hooks")
        if isinstance(hooks, list):
            remaining = [hook for hook in hooks if not (isinstance(hook, dict) and hook.get(MARKER))]
            if remaining:
                item = dict(item)
                item["hooks"] = remaining
                kept.append(item)
            continue
        if item.get(MARKER):
            continue
        kept.append(item)
    return kept


def _attach(stop_list: list[Any], entry: dict[str, Any]) -> list[Any]:
    """把我们的条目放进第一个真正的 hooks 组里（ZCode 只认组内的 hooks 数组）。"""
    cleaned = _strip_aiwatch(stop_list)
    for group in cleaned:
        hooks = group.get("hooks")
        if isinstance(hooks, list):
            hooks.append(entry)
            return cleaned
    cleaned.append({"hooks": [entry]})
    return cleaned


def installed(config: dict[str, Any]) -> bool:
    """只有在 Stop 组里的条目才算装好（防止条目放错位置却显示已注册）。"""
    if not isinstance(config, dict):
        return False
    hooks = config.get("hooks")
    if not isinstance(hooks, dict):
        return False
    events = hooks.get("events")
    if not isinstance(events, dict):
        return False
    stop = events.get("Stop")
    if not isinstance(stop, list):
        return False
    for group in stop:
        if not isinstance(group, dict):
            continue
        for item in group.get("hooks") or []:
            if isinstance(item, dict) and item.get(MARKER):
                return True
    return False


def status() -> tuple[bool, str]:
    path = zcode_config_path()
    if not path.exists():
        return False, f"没找到 ZCode 配置：{path}"
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return False, f"读 ZCode 配置失败：{exc}"
    if installed(config):
        return True, f"已注册（{path}）"
    return False, f"尚未注册（{path}）"


def hook_json() -> str:
    """返回一段可直接粘贴进 ZCode 配置的钩子 JSON（手动模式用）。"""
    node = find_node() or "C:\\Program Files\\nodejs\\node.exe"
    source = hook_source()
    payload = {
        "hooks": {
            "enabled": True,
            "events": {"Stop": [_entry(node, source)]},
        }
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def _perm_hint(exc: OSError, config_path: Path) -> str:
    if isinstance(exc, PermissionError):
        return (
            f"没有权限写 ZCode 配置（{config_path}）。\n\n"
            "两个办法：\n"
            "1) 右键 AIWatch → 以管理员身份运行，再点一次「注册钩子」；\n"
            "2) 点「复制钩子 JSON」，手动粘贴进上面这个 config.json 的 hooks.events.Stop 里（需重启 ZCode）。"
        )
    return f"写 ZCode 配置失败：{exc}"


def install(ensure_enabled: bool = True) -> tuple[bool, str]:
    """把 Stop 钩子写进 ZCode 配置；返回 (成功, 人能看懂的信息)。"""
    from .paths import resolve as resolve_paths

    source = hook_source()
    if not source.exists():
        return False, f"找不到钩子脚本：{source}"

    node = find_node()
    if not node:
        return False, "没找到 node.exe，请先安装 Node.js（ZCode 自己也需要它）"

    paths = resolve_paths()
    target = paths.hooks / HOOK_SCRIPT_NAME
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists() or target.read_bytes() != source.read_bytes():
            shutil.copyfile(source, target)
    except OSError as exc:
        return False, f"复制钩子脚本失败：{exc}"

    config_path = zcode_config_path()
    if not config_path.exists():
        return False, f"没找到 ZCode 配置：{config_path}（先用 ZCode 跑一次再来）"
    try:
        raw = config_path.read_text(encoding="utf-8")
        config = json.loads(raw) if raw.strip() else {}
    except (OSError, ValueError) as exc:
        return False, f"读 ZCode 配置失败：{exc}"
    if not isinstance(config, dict):
        return False, "ZCode 配置不是 JSON 对象，放弃修改"

    hook_script = target if target.exists() else source
    entry = _entry(node, hook_script)
    hooks = config.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        return False, "ZCode 配置里的 hooks 字段格式不认识，放弃修改"
    if ensure_enabled:
        hooks["enabled"] = True
    events = hooks.setdefault("events", {})
    if not isinstance(events, dict):
        return False, "ZCode 配置里的 hooks.events 格式不认识，放弃修改"
    stop_list = events.get("Stop")
    if not isinstance(stop_list, list):
        stop_list = []
    events["Stop"] = _attach(stop_list, entry)

    backup = config_path.with_name(f"{config_path.name}.aiwatch-bak-{time.strftime('%Y%m%d-%H%M%S')}")
    try:
        shutil.copyfile(config_path, backup)
        config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except OSError as exc:
        return False, _perm_hint(exc, config_path)
    log.info("已注册 ZCode Stop 钩子：%s -> %s（备份 %s）", hook_script, config_path, backup.name)
    return True, f"已注册 ZCode 完成钩子\n钩子：{hook_script}\n配置：{config_path}\n备份：{backup.name}"


def uninstall() -> tuple[bool, str]:
    config_path = zcode_config_path()
    if not config_path.exists():
        return False, f"没找到 ZCode 配置：{config_path}"
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return False, f"读 ZCode 配置失败：{exc}"
    hooks = config.get("hooks") if isinstance(config, dict) else None
    if not isinstance(hooks, dict):
        return True, "ZCode 配置里没有 hooks，无需卸载"
    events = hooks.get("events")
    if isinstance(events, dict) and isinstance(events.get("Stop"), list):
        events["Stop"] = _strip_aiwatch(events["Stop"])
    backup = config_path.with_name(f"{config_path.name}.aiwatch-bak-{time.strftime('%Y%m%d-%H%M%S')}")
    try:
        shutil.copyfile(config_path, backup)
        config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except OSError as exc:
        return False, _perm_hint(exc, config_path)
    return True, f"已卸载 ZCode 完成钩子（备份 {backup.name}）"


__all__ = [
    "install",
    "uninstall",
    "status",
    "zcode_config_path",
    "find_node",
    "hook_source",
    "hook_json",
]
