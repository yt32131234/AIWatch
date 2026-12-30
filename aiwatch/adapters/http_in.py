"""本地 HTTP 回调适配器：`POST /event`。

安全约束：
- 只绑定 127.0.0.1；
- 必须带 `Authorization: Bearer <token>`（`/health` 除外）；
- 请求体 ≤ 4KiB，解析失败一律 400，不入队；
- 只做校验与入队，立即 202，绝不在请求线程里做窗口操作。
"""

from __future__ import annotations

import hmac
import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable

from ..core.constants import (
    ALL_SOURCES,
    EVENT_KINDS,
    HTTP_MAX_CONNECTIONS,
    HTTP_READ_TIMEOUT_S,
    MAX_EVENT_BYTES,
)

log = logging.getLogger(__name__)

EventSink = Callable[[dict[str, Any]], tuple[int, dict[str, Any]]]
StatusProvider = Callable[[], dict[str, Any]]


class _Handler(BaseHTTPRequestHandler):
    server_version = "AIWatch/0.1"
    protocol_version = "HTTP/1.1"

    # 由 EventServer 注入
    token: str = ""
    sink: EventSink | None = None
    status_provider: StatusProvider | None = None

    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: D401 - 覆盖基类
        log.debug("HTTP %s - %s", self.address_string(), fmt % args)

    # ------------------------------------------------------------ 工具
    def _send_json(self, code: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _authorized(self) -> bool:
        if not self.token:
            return False
        header = self.headers.get("Authorization") or ""
        expected = f"Bearer {self.token}"
        return hmac.compare_digest(header, expected)

    # ------------------------------------------------------------ 路由
    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler 约定
        if self.path.split("?")[0] == "/health":
            self._send_json(200, {"app": "AIWatch", "ok": True})
            return
        if self.path.split("?")[0] == "/status":
            if not self._authorized():
                self._send_json(401, {"ok": False, "error": "unauthorized"})
                return
            provider = self.status_provider
            payload = provider() if provider else {}
            self._send_json(200, {"ok": True, **payload})
            return
        self._send_json(404, {"ok": False, "error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        if self.path.split("?")[0] != "/event":
            self._send_json(404, {"ok": False, "error": "not found"})
            return
        if not self._authorized():
            self._send_json(401, {"ok": False, "error": "unauthorized"})
            return

        length_header = self.headers.get("Content-Length")
        try:
            length = int(length_header or "0")
        except ValueError:
            self._send_json(400, {"ok": False, "error": "bad length"})
            return
        if length <= 0:
            self._send_json(400, {"ok": False, "error": "empty body"})
            return
        if length > MAX_EVENT_BYTES:
            self._send_json(413, {"ok": False, "error": "payload too large"})
            return
        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_json(400, {"ok": False, "error": "invalid json"})
            return
        if not isinstance(payload, dict):
            self._send_json(400, {"ok": False, "error": "json object required"})
            return
        source = str(payload.get("source") or "")
        kind = str(payload.get("kind") or "")
        agent_id = str(payload.get("agent_id") or "").strip()
        if source not in ALL_SOURCES:
            self._send_json(400, {"ok": False, "error": f"unknown source {source!r}"})
            return
        if kind not in EVENT_KINDS:
            self._send_json(400, {"ok": False, "error": f"unknown kind {kind!r}"})
            return
        if not agent_id or len(agent_id) > 64:
            self._send_json(400, {"ok": False, "error": "agent_id required (<=64)"})
            return

        sink = self.sink
        if sink is None:
            self._send_json(503, {"ok": False, "error": "sink unavailable"})
            return
        try:
            code, response = sink(payload)
        except Exception:  # noqa: BLE001 - HTTP 层兜底，避免线程死掉
            log.exception("事件处理异常")
            self._send_json(500, {"ok": False, "error": "internal error"})
            return
        self._send_json(code, response)


class EventServer:
    def __init__(
        self,
        token: str,
        sink: EventSink,
        status_provider: StatusProvider | None = None,
        host: str = "127.0.0.1",
        port: int = 0,
    ) -> None:
        self.token = token
        self.sink = sink
        self.status_provider = status_provider
        self.host = host
        self.requested_port = port
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._error = ""

    @property
    def port(self) -> int:
        if self._server is None:
            return 0
        return int(self._server.server_address[1])

    @property
    def error(self) -> str:
        return self._error

    def start(self) -> bool:
        if self._server is not None:
            return True
        handler = type(
            "AIWatchHandler",
            (_Handler,),
            {
                "token": self.token,
                "sink": staticmethod(self.sink),
                "status_provider": staticmethod(self.status_provider) if self.status_provider else None,
            },
        )
        try:
            server = ThreadingHTTPServer((self.host, self.requested_port), handler)
            server.daemon_threads = True
            server.request_queue_size = HTTP_MAX_CONNECTIONS
            server.timeout = HTTP_READ_TIMEOUT_S
        except OSError as exc:
            self._error = f"监听 {self.host}:{self.requested_port} 失败: {exc}"
            log.error(self._error)
            return False
        self._server = server
        self._thread = threading.Thread(target=server.serve_forever, name="EventServer", daemon=True)
        self._thread.start()
        log.info("事件服务已启动: http://%s:%d/event", self.host, self.port)
        return True

    def stop(self) -> None:
        if self._server is not None:
            try:
                self._server.shutdown()
                self._server.server_close()
            except OSError:
                pass
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
