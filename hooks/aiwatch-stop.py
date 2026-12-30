"""AIWatch 的通用「任务完成」回调脚本（没有 Node 时用 Python 版）。

用法（ZCode/Trae/其它支持外部命令的客户端）：
    python aiwatch-stop.py  < payload.json

stdin 里可以给 JSON（各客户端字段不同，这里尽量兼容），也可以什么都不给。
退出码始终是 0：钩子绝不能拖住主程序。
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from urllib import request


def _app_home() -> Path:
    override = os.environ.get("AIWATCH_HOME", "").strip()
    if override:
        return Path(override).expanduser()
    local = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or os.path.expanduser("~")
    return Path(local) / "AIWatch"


def _config() -> dict:
    for name in ("config.json", "aiwatch.json"):
        try:
            return json.loads((_app_home() / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
    return {}


def _session_id(payload: dict) -> str:
    for key in ("session_id", "sessionId", "conversation_id", "transcript_path"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return Path(value.strip()).name[:64]
    session = payload.get("session")
    if isinstance(session, dict) and isinstance(session.get("id"), str):
        return session["id"][:64]
    return "zcode"


def _summary(payload: dict) -> str:
    for key in ("summary", "message", "last_assistant_message", "text"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()[:120]
    return ""


def main() -> int:
    try:
        raw = sys.stdin.read(1024 * 1024)
    except (OSError, ValueError):
        raw = ""
    try:
        payload = json.loads(raw) if raw.strip() else {}
    except ValueError:
        payload = {}
    if not isinstance(payload, dict):
        payload = {}

    config = _config()
    signal = config.get("signal") or {}
    token = os.environ.get("AIWATCH_TOKEN") or signal.get("token") or ""
    if not token:
        return 0
    url = os.environ.get("AIWATCH_URL") or f"http://127.0.0.1:{int(signal.get('port') or 17860)}/event"
    body = {
        "source": "hook",
        "agent_id": os.environ.get("AIWATCH_AGENT_ID", "zcode"),
        "kind": "done",
        "session_id": _session_id(payload),
        "summary": _summary(payload) or "任务已完成",
    }
    try:
        req = request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
            method="POST",
        )
        with request.urlopen(req, timeout=3) as response:
            response.read()
    except Exception:  # noqa: BLE001 - 失败就静默，绝不打扰主程序
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
