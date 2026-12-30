"""Quiet Orbit desktop shell backed by Microsoft Edge (``--app`` mode).

The original pywebview shell needs pythonnet + WinForms interop.  On some
machines ``Window.evaluate_js`` never completes from a background thread, which
also blocks pywebview's own ``pywebview.api`` bridge injection.  This shell
keeps the exact same Web UI but talks to it over a loopback-only HTTP API,
rendered inside a chromeless Edge app window.  No .NET / pythonnet is involved.
"""
from __future__ import annotations

import json
import logging
import mimetypes
import os
import secrets
import shutil
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

log = logging.getLogger(__name__)

_TITLE_MARK = "AIWatch"
_ALLOWED = {
    "boot", "poll", "meta", "save_config", "reset_config", "export_config",
    "set_autostart", "test_notification", "restore_previous",
    "hide_entertainment", "toggle_pause", "mark_done", "confirm",
    "test_voice", "get_candidates", "open_data_dir", "open_logs_dir",
    "log_tail", "wechat_start", "wechat_qr_png", "wechat_cancel",
    "wechat_verify", "wechat_test", "wechat_logout",
    "window_minimize", "window_toggle_maximize", "window_close", "window_show",
}


def _find_edge() -> str | None:
    candidates = [
        os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%LocalAppData%\Microsoft\Edge\Application\msedge.exe"),
    ]
    for item in candidates:
        if item and "%" not in item and Path(item).is_file():
            return str(Path(item))
    return shutil.which("msedge") or shutil.which("msedge.exe")


def _enum_app_windows(pid: int | None = None) -> list[int]:
    """找本程序启动的那个 Edge 应用窗口。

    ``--app`` 窗口的标题常是 ``127.0.0.1_/`` 而不是页面标题，不能靠标题匹配；
    用我们自己启动的 Edge 进程 pid 精确识别，避免误伤用户正在用的 Edge。
    """
    if not pid:
        return []
    try:
        import win32gui
        import win32process
    except Exception:
        return []
    found: list[int] = []

    def _cb(hwnd: int, _extra: Any) -> bool:
        try:
            if not win32gui.IsWindowVisible(hwnd):
                return True
            cls = win32gui.GetClassName(hwnd)
            _thread, wpid = win32process.GetWindowThreadProcessId(hwnd)
            if wpid == pid and cls == "Chrome_WidgetWin_1":
                found.append(hwnd)
        except Exception:
            pass
        return True

    try:
        win32gui.EnumWindows(_cb, None)
    except Exception:
        pass
    return found


class EdgeUi:
    """Runs the loopback UI API server and owns the Edge app window."""

    def __init__(self, app: Any) -> None:
        self.app = app
        self.edge_path = _find_edge()
        self.server: ThreadingHTTPServer | None = None
        self.thread: threading.Thread | None = None
        self.port = 0
        self.token = secrets.token_hex(24)
        self._proc: subprocess.Popen[bytes] | None = None
        self._closed_by_api = False
        self._server_ready = threading.Event()

    # ------------------------------------------------------------------ utils
    @staticmethod
    def available() -> bool:
        return os.name == "nt" and _find_edge() is not None

    def url(self, page: str = "") -> str:
        suffix = f"&page={page}" if page else ""
        return f"http://127.0.0.1:{self.port}/?token={self.token}{suffix}"

    def _web_dir(self) -> Path:
        from ..app_v2 import _web_dir

        return _web_dir()

    def _profile_dir(self) -> Path:
        return self.app.paths.root / "edge-profile"

    def _write_runtime_file(self) -> None:
        target = self.app.paths.root / "ui.json"
        try:
            payload = {"port": self.port, "token": self.token, "pid": os.getpid(),
                       "url": f"http://127.0.0.1:{self.port}/"}
            target.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        except Exception:
            log.debug("ui.json write failed", exc_info=True)

    def _remove_runtime_file(self) -> None:
        try:
            (self.app.paths.root / "ui.json").unlink()
        except Exception:
            pass

    # ------------------------------------------------------------------ server
    def _start_server(self) -> None:
        outer = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "AIWatchUI/2"

            def log_message(self, fmt: str, *args: Any) -> None:
                log.debug("ui-http " + fmt, *args)

            def _send(self, code: int, body: bytes, ctype: str) -> None:
                try:
                    self.send_response(code)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.end_headers()
                    self.wfile.write(body)
                except Exception:
                    pass

            def _json(self, code: int, payload: Any) -> None:
                data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self._send(code, data, "application/json; charset=utf-8")

            def do_GET(self) -> None:  # noqa: N802
                try:
                    path = urlsplit(self.path).path
                    if path in ("/", ""):
                        path = "/index.html"
                    if path == "/favicon.ico":
                        self._send(204, b"", "image/x-icon")
                        return
                    root = outer._web_dir().resolve()
                    rel = path.lstrip("/").replace("\\", "/")
                    target = (root / rel).resolve()
                    if root not in target.parents and target != root:
                        self._send(403, b"forbidden", "text/plain")
                        return
                    if not target.is_file():
                        self._send(404, b"not found", "text/plain")
                        return
                    data = target.read_bytes()
                    # Windows 的 mimetypes 会读注册表，.js 可能被识别成 text/plain；
                    # 带 nosniff 的 text/plain 脚本会被浏览器拒绝执行。这里显式指定。
                    suffix = target.suffix.lower()
                    mime = {
                        ".html": "text/html",
                        ".js": "text/javascript",
                        ".css": "text/css",
                        ".json": "application/json",
                        ".svg": "image/svg+xml",
                        ".png": "image/png",
                        ".ico": "image/x-icon",
                    }.get(suffix) or mimetypes.guess_type(str(target))[0] or "application/octet-stream"
                    if mime.startswith("text/") or mime in ("application/javascript", "application/json", "image/svg+xml"):
                        mime += "; charset=utf-8"
                    self._send(200, data, mime)
                except Exception:
                    log.exception("ui-http GET failed")
                    self._send(500, b"error", "text/plain")

            def do_POST(self) -> None:  # noqa: N802
                try:
                    if urlsplit(self.path).path != "/api/call":
                        self._send(404, b"not found", "text/plain")
                        return
                    if not secrets.compare_digest(self.headers.get("X-AIWatch-Token", ""), outer.token):
                        self._json(403, {"ok": False, "error": "forbidden"})
                        return
                    length = int(self.headers.get("Content-Length", "0") or 0)
                    if length <= 0 or length > 4 * 1024 * 1024:
                        self._json(413, {"ok": False, "error": "payload too large"})
                        return
                    payload = json.loads(self.rfile.read(length).decode("utf-8"))
                    name = str(payload.get("name", ""))
                    args = payload.get("args") or []
                    log.debug("ui-api call: %s", name)
                    if name not in _ALLOWED or not isinstance(args, list):
                        self._json(400, {"ok": False, "error": f"unknown action: {name}"})
                        return
                    fn = getattr(outer.app.api, name, None)
                    if not callable(fn):
                        self._json(400, {"ok": False, "error": f"action unavailable: {name}"})
                        return
                    try:
                        result = fn(*args)
                    except TypeError as exc:
                        self._json(400, {"ok": False, "error": f"bad arguments for {name}: {exc}"})
                        return
                    self._json(200, {"ok": True, "result": result})
                except Exception as exc:
                    log.exception("ui-http POST failed")
                    self._json(500, {"ok": False, "error": str(exc)})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.port = int(self.server.server_address[1])
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.2},
                                       name="aiwatch-ui-http", daemon=True)
        self.thread.start()
        self._server_ready.set()
        self._write_runtime_file()
        log.info("Quiet Orbit UI server: http://127.0.0.1:%d/ (loopback only)", self.port)

    # ------------------------------------------------------------------ window
    def _hwnd(self) -> int:
        pid = self._proc.pid if self._proc is not None and self._proc.poll() is None else None
        wins = _enum_app_windows(pid)
        return wins[0] if wins else 0

    def _window_alive(self) -> bool:
        return bool(self._hwnd())

    def launch(self, page: str = "") -> None:
        if not self.edge_path:
            return
        profile = self._profile_dir()
        profile.mkdir(parents=True, exist_ok=True)
        args = [
            self.edge_path,
            f"--app={self.url(page)}",
            f"--user-data-dir={profile}",
            "--window-size=1260,860",
            "--force-dark-mode",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-sync",
            "--disable-extensions",
            "--disable-background-mode",
            "--disable-features=msEdgeSidebarV2,msEdgeHubApps,msImplicitSignin",
            # 这个 Edge 实例只承载本机 127.0.0.1 的 AIWatch 页面，使用独立
            # user-data-dir；PyInstaller 打包后的父进程会让 Edge 的渲染进程
            # 沙盒无法启动（只留下空白灰窗），--no-sandbox 实测可恢复渲染。
            # --test-type 用来隐藏 Edge 针对 --no-sandbox 弹出的顶部警告条；
            # 二者只作用于这个专用、仅加载本机页面的独立 profile。
            "--no-sandbox",
            "--test-type",
        ]
        if os.environ.get("AIWATCH2_EDGE_VERBOSE", "").strip() == "1":
            args += ["--enable-logging=stderr", "--v=1"]
        edge_log = None
        try:
            log_dir = Path(self.app.paths.logs)
            log_dir.mkdir(parents=True, exist_ok=True)
            mode = "w" if os.environ.get("AIWATCH2_EDGE_VERBOSE", "").strip() == "1" else "a"
            edge_log = open(log_dir / "edge-launcher.log", mode, encoding="utf-8", errors="replace")
        except Exception:
            edge_log = None
        startup = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            self._proc = subprocess.Popen(args, stdout=edge_log or subprocess.DEVNULL,
                                          stderr=edge_log or subprocess.DEVNULL,
                                          stdin=subprocess.DEVNULL, creationflags=startup)
            self._closed_by_api = False
            log.info("Edge app window launched pid=%s", getattr(self._proc, "pid", "?"))
        except Exception:
            log.exception("launch Edge app window failed")
        finally:
            if edge_log is not None:
                edge_log.close()

    def minimize(self) -> None:
        try:
            import win32con
            import win32gui

            hwnd = self._hwnd()
            if hwnd:
                win32gui.ShowWindow(hwnd, win32con.SW_MINIMIZE)
        except Exception:
            log.debug("edge minimize failed", exc_info=True)

    def toggle_maximize(self) -> None:
        try:
            import win32con
            import win32gui

            hwnd = self._hwnd()
            if hwnd:
                win32gui.ShowWindow(hwnd, win32con.SW_RESTORE if win32gui.IsZoomed(hwnd) else win32con.SW_MAXIMIZE)
        except Exception:
            log.debug("edge maximize failed", exc_info=True)

    def _kill_proc(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is None:
            return
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=2.5)
                except Exception:
                    pass
            if proc.poll() is None:
                startup = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               creationflags=startup, timeout=8, check=False)
        except Exception:
            log.debug("kill Edge proc failed", exc_info=True)

    def hide_window(self) -> None:
        try:
            import win32con
            import win32gui

            hwnd = self._hwnd()
            self._closed_by_api = True
            if hwnd:
                win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
            # Dedicated profile: closing the last app window normally exits the
            # whole Edge process tree.  Fall back to terminating our own tree.
            deadline = time.time() + 2.0
            while time.time() < deadline and self._hwnd():
                time.sleep(0.1)
            if self._proc is not None and self._proc.poll() is None:
                self._kill_proc()
        except Exception:
            log.debug("edge hide failed", exc_info=True)

    def show_window(self, page: str = "") -> None:
        try:
            import win32con
            import win32gui

            hwnd = self._hwnd()
            if hwnd:
                if win32gui.IsIconic(hwnd):
                    win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
                else:
                    win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
                try:
                    win32gui.SetForegroundWindow(hwnd)
                except Exception:
                    pass
                return
            if page:
                self.launch(page)
            else:
                self.launch()
        except Exception:
            log.debug("edge show failed", exc_info=True)

    # ------------------------------------------------------------------ lifecycle
    def start(self) -> None:
        self._start_server()
        self.app._after_start()
        if not self.app.minimized and os.environ.get("AIWATCH2_EDGE_LAUNCH", "1") != "0":
            self.launch()

    def stop(self) -> None:
        try:
            if self._hwnd():
                self.hide_window()
            else:
                self._kill_proc()
        except Exception:
            pass
        try:
            if self.server is not None:
                self.server.shutdown()
                self.server.server_close()
                self.server = None
        except Exception:
            pass
        self._remove_runtime_file()

    def run(self) -> int:
        self.start()
        try:
            while not self.app._quitting:
                time.sleep(0.25)
        except KeyboardInterrupt:
            pass
        finally:
            # app.quit() may already have stopped us; stop() is idempotent.
            self.stop()
        return 0
