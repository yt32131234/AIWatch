"""Managed official WeChat ilink bridge (Node child process + JSON lines)."""
from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger(__name__)


def _bridge_script() -> Path | None:
    candidates: list[Path] = []
    frozen = getattr(sys, "frozen", False)
    if frozen:
        base = Path(sys.executable).resolve().parent
        candidates += [base / "wechat_bridge" / "bridge.mjs", base / "_internal" / "wechat_bridge" / "bridge.mjs"]
    candidates += [
        Path(__file__).resolve().parents[2] / "wechat_bridge" / "bridge.mjs",
        Path(__file__).resolve().parents[1] / "wechat_bridge" / "bridge.mjs",
    ]
    return next((p for p in candidates if p.is_file()), None)


def node_path() -> str | None:
    return os.environ.get("AIWATCH_NODE") or shutil.which("node") or next(
        (p for p in (r"C:\Program Files\nodejs\node.exe", r"C:\Program Files (x86)\nodejs\node.exe") if Path(p).is_file()), None
    )


class WeChatBridge:
    """Thread-safe bridge client. Never raises from event threads."""

    def __init__(self, state_dir: Path, on_event: Callable[[str, dict[str, Any]], None] | None = None) -> None:
        self.state_dir = Path(state_dir)
        self.on_event = on_event
        self._proc: subprocess.Popen[str] | None = None
        self._reader: threading.Thread | None = None
        self._write_lock = threading.RLock()
        self._pending: dict[int, tuple[threading.Event, dict[str, Any]]] = {}
        self._next = 0
        self._stopped = threading.Event()
        self._lifecycle_lock = threading.RLock()
        self.state: dict[str, Any] = {"available": False, "connected": False, "configured": False, "paired": False, "qr": "", "login_status": "idle", "error": ""}

    # ---------------- lifecycle
    def start(self) -> bool:
        with self._lifecycle_lock:
            if self._proc is not None and self._proc.poll() is None:
                return True
            script = _bridge_script()
            node = node_path()
            if not script or not node:
                self.state.update(available=False, error="缺少微信组件（Node.js 或 wechat_bridge）")
                return False
            self.state_dir.mkdir(parents=True, exist_ok=True)
            state = self.state_dir / "state"
            (state / "credentials").mkdir(parents=True, exist_ok=True)
            env = dict(os.environ)
            env.update(OPENCLAW_STATE_DIR=str(state), OPENCLAW_OAUTH_DIR=str(state / "credentials"), NO_COLOR="1", PYTHONIOENCODING="utf-8")
            creation = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW
            try:
                self._proc = subprocess.Popen(
                    [node, str(script)], cwd=str(script.parent), env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace", bufsize=1, creationflags=creation,
                )
            except OSError as exc:
                self.state.update(available=False, error=f"微信组件启动失败：{exc}")
                return False
            self._stopped.clear()
            self.state.update(available=True, error="")
            self._reader = threading.Thread(target=self._read_loop, args=(self._proc,), name="WeChatBridgeReader", daemon=True)
            self._reader.start()
            self._emit("state", dict(self.state))
            return True

    def stop(self) -> None:
        self._stopped.set()
        proc = self._proc
        self._proc = None
        if proc is not None:
            try:
                self._write({"id": 0, "method": "bridge.shutdown"})
            except Exception:
                pass
            try:
                proc.wait(timeout=1.5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
            try:
                proc.stdin.close()  # type: ignore[union-attr]
            except Exception:
                pass
        for event, box in list(self._pending.values()):
            box["ok"] = False
            box["error"] = {"code": "E_STOPPED", "message": "微信组件已停止"}
            event.set()
        self.state.update(available=False)
        self._emit("state", dict(self.state))

    # ---------------- protocol
    def _write(self, obj: dict[str, Any]) -> None:
        proc = self._proc
        if proc is None or proc.stdin is None:
            raise RuntimeError("微信组件未运行")
        with self._write_lock:
            proc.stdin.write(json.dumps(obj, ensure_ascii=False) + "\n")
            proc.stdin.flush()

    def _read_loop(self, proc: subprocess.Popen[str]) -> None:
        try:
            assert proc.stdout is not None
            for line in proc.stdout:
                line = line.strip()
                if not line:
                    continue
                try:
                    msg = json.loads(line)
                except json.JSONDecodeError:
                    continue
                self._dispatch(msg)
        except Exception:
            log.debug("wechat bridge reader ended", exc_info=True)
        finally:
            if proc is self._proc:
                self.state.update(available=False, error="微信组件已退出")
                self._emit("state", dict(self.state))
            for event, box in list(self._pending.values()):
                if not event.is_set():
                    box.update(ok=False, error={"code": "E_EXIT", "message": "微信组件已退出"})
                    event.set()

    def _dispatch(self, msg: dict[str, Any]) -> None:
        if "id" in msg and "event" not in msg:
            box = self._pending.pop(int(msg["id"]), None)
            if box:
                box[1].update(msg)
                box[0].set()
            return
        event = str(msg.get("event") or "")
        if not event:
            return
        if event == "login.qr_ready":
            self.state.update(qr=str(msg.get("qr") or ""), login_status="wait", available=True, error="")
        elif event == "login.scanned":
            self.state.update(login_status="scanned")
        elif event == "login.verify_required":
            self.state.update(login_status="verify_required")
        elif event == "login.connected":
            self.state.update(login_status="connected", connected=True, configured=True, paired=False,
                              qr="", account_id=str(msg.get("account_id") or self.state.get("account_id") or ""), error="")
        elif event == "pair.completed":
            self.state.update(paired=True, connected=True, user_masked=str(msg.get("user_masked") or ""), error="")
        elif event == "login.error":
            self.state.update(login_status="error", error=str(msg.get("message") or "微信登录失败"))
        elif event == "login.expired":
            self.state.update(login_status="expired", qr="")
        elif event == "bridge.ready":
            self.state.update(status_event="ready")
        elif event in ("connection.error", "login.verify_required"):
            if event == "connection.error":
                self.state.update(error=str(msg.get("message") or "微信连接异常"))
        self._emit(event, msg)

    def _emit(self, event: str, data: dict[str, Any]) -> None:
        if self.on_event:
            try:
                self.on_event(event, data)
            except Exception:
                log.exception("wechat callback failed")

    def call(self, method: str, args: dict[str, Any] | None = None, timeout: float = 45.0) -> dict[str, Any]:
        if not self.start():
            return {"ok": False, "error": {"code": "E_UNAVAILABLE", "message": self.state.get("error") or "微信组件不可用"}}
        with self._write_lock:
            self._next += 1
            mid = self._next
        ev = threading.Event()
        box: dict[str, Any] = {}
        self._pending[mid] = (ev, box)
        try:
            self._write({"id": mid, "method": method, "args": args or {}})
            if not ev.wait(timeout):
                return {"ok": False, "error": {"code": "E_TIMEOUT", "message": "微信组件响应超时"}}
            return box
        except Exception as exc:
            return {"ok": False, "error": {"code": "E_IO", "message": str(exc)}}
        finally:
            self._pending.pop(mid, None)

    def refresh(self) -> dict[str, Any]:
        res = self.call("account.status", timeout=12)
        if res.get("ok"):
            self.state.update(available=True, connected=bool(res.get("connected")), configured=bool(res.get("configured")),
                              paired=bool(res.get("paired")), account_id=str(res.get("account_id") or ""),
                              user_masked=str(res.get("user_masked") or ""))
        return res

    def status(self) -> dict[str, Any]:
        return dict(self.state)
