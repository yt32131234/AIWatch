"""AIWatch 2.0 — Quiet Orbit desktop shell (Edge app window + tray + HUD + hotkeys)."""
from __future__ import annotations

import argparse
import base64
import io
import json
import logging
import os
import sys
import threading
import time
import traceback
import urllib.request
from pathlib import Path
from typing import Any

from .core import config as config_mod
from .core.config import Config
from .core.constants import APP_ID, VERSION
from .runtime_v2 import RuntimeV2
from .services import autostart
from .services.instance import SingleInstance
from .services.log import install_excepthook, setup
from .services.paths import Paths, resolve
from .services.store import Store
from .ui.hotkey import Hotkey
from .ui.hud_service import HudService
from .ui.tray import TrayIcon

log = logging.getLogger(__name__)


def _web_dir() -> Path:
    frozen = getattr(sys, "frozen", False)
    if frozen:
        base = Path(sys.executable).resolve().parent
        for candidate in (base / "web", base / "_internal" / "web"):
            if (candidate / "index.html").is_file():
                return candidate
    return Path(__file__).resolve().parent / "web"


def _qr_png(qr: str) -> str:
    try:
        import qrcode

        q = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=8, border=3)
        q.add_data(qr)
        q.make(fit=True)
        img = q.make_image(fill_color="#0A0E16", back_color="white")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:
        log.debug("qr render failed", exc_info=True)
        return ""


def _activate_existing(paths: Paths) -> bool:
    """唤醒已在运行的实例（它可能只待在托盘里，界面窗口已关闭）。"""
    try:
        ui = json.loads((paths.root / "ui.json").read_text(encoding="utf-8"))
        port = int(ui.get("port") or 0)
        token = str(ui.get("token") or "")
        if not port or not token:
            return False
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/call",
            data=json.dumps({"name": "window_show", "args": []}).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-AIWatch-Token": token},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=2.5) as resp:
            return bool(json.loads(resp.read().decode("utf-8")).get("ok"))
    except Exception:
        log.debug("activate existing instance failed", exc_info=True)
        return False


class Api:
    """Methods exposed to the WebView as window.pywebview.api.*"""

    def __init__(self, app: "AppV2") -> None:
        self.app = app

    # ---------- state
    def boot(self) -> dict[str, Any]:
        return self.app.boot_payload()

    def poll(self) -> dict[str, Any]:
        return self.app.rt.snapshot()

    def meta(self) -> dict[str, Any]:
        return self.app.meta_payload()

    # ---------- config
    def save_config(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self.app.save_config(payload)

    def reset_config(self) -> dict[str, Any]:
        return self.app.save_config(Config.defaults().to_mapping())

    def export_config(self) -> dict[str, Any]:
        return self.app.export_config()

    def set_autostart(self, enabled: bool) -> dict[str, Any]:
        return self.app.set_autostart(enabled)

    # ---------- actions
    def test_notification(self) -> dict[str, Any]:
        return self.app.test_notification()

    def restore_previous(self) -> dict[str, Any]:
        n = self.app.rt.restore_previous()
        return {"ok": True, "restored": n, "message": f"已恢复 {n} 个窗口" if n else "没有可恢复的窗口"}

    def hide_entertainment(self) -> dict[str, Any]:
        res = self.app.rt.entertainment.minimize_all(self.app.rt.config.selected_apps())
        return {"ok": True, "message": f"已收起 {res.get('minimized', 0)} 个娱乐窗口", **res}

    def toggle_pause(self) -> dict[str, Any]:
        return self.app.rt.resume() if self.app.rt.paused else self.app.rt.pause()

    def mark_done(self, agent_id: str = "") -> dict[str, Any]:
        return self.app.rt.mark_done(agent_id)

    def confirm(self, agent_id: str, session_id: str = "") -> dict[str, Any]:
        return self.app.rt.confirm(agent_id, session_id)

    def test_voice(self, text: str = "") -> dict[str, Any]:
        return self.app.test_voice(text)

    # ---------- system
    def get_candidates(self) -> list[dict[str, Any]]:
        return self.app.get_candidates()

    def open_data_dir(self) -> dict[str, Any]:
        return self.app.open_path(self.app.paths.root)

    def open_logs_dir(self) -> dict[str, Any]:
        return self.app.open_path(self.app.paths.logs)

    def log_tail(self, lines: int = 120) -> str:
        try:
            path = self.app.paths.logs / "aiwatch.log"
            if not path.exists():
                return ""
            content = path.read_text(encoding="utf-8", errors="replace").splitlines()
            return "\n".join(content[-max(10, min(500, int(lines))):])
        except Exception:
            return ""

    # ---------- WeChat
    def wechat_start(self) -> dict[str, Any]:
        return self.app.wechat_start()

    def wechat_qr_png(self, qr: str = "") -> str:
        qr = qr or self.app.rt.wechat.status().get("qr", "")
        return _qr_png(qr) if qr else ""

    def wechat_cancel(self) -> dict[str, Any]:
        return self.app.wechat_cancel()

    def wechat_verify(self, code: str) -> dict[str, Any]:
        return self.app.wechat_verify(code)

    def wechat_test(self) -> dict[str, Any]:
        return self.app.wechat_test()

    def wechat_logout(self) -> dict[str, Any]:
        return self.app.wechat_logout()

    # ---------- window
    def window_minimize(self) -> None:
        if getattr(self.app, "edge", None) is not None:
            self.app.edge.minimize()
            return
        try:
            self.app.window.minimize()
        except Exception:
            pass

    def window_toggle_maximize(self) -> None:
        self.app.toggle_maximize()

    def window_close(self) -> None:
        self.app.hide_window()

    def window_show(self) -> dict[str, Any]:
        self.app.show_window()
        return {"ok": True}


class AppV2:
    def __init__(self, paths: Paths, cfg: Config, store: Store, minimized: bool = False, debug: bool = False) -> None:
        self.paths = paths
        self.store = store
        self.minimized = minimized
        self.debug = debug
        self.window: Any = None
        self.edge: Any = None
        self._quitting = False
        self._maximized = False
        self.hud = HudService(on_click=self.show_window, on_double_click=self.show_window, seconds=cfg.behavior.hud_seconds)
        self.rt = RuntimeV2(cfg, paths, store, hud=self._hud_show, on_change=self._on_rt_change)
        self.api = Api(self)
        self.tray: TrayIcon | None = None
        self.hotkeys: list[tuple[str, Hotkey]] = []
        self.hotkey_info: list[dict[str, Any]] = []
        self._last_state_json = ""
        self._last_push = 0.0
        self._push_lock = threading.Lock()

    # ---------------------------------------------------------------- runtime hooks
    def _hud_show(self, text: str, level: str) -> None:
        self.hud.show(text, level)

    def _on_rt_change(self) -> None:
        """Push state into the WebView at most ~4 times a second."""
        if self.edge is not None:
            return  # Edge shell polls through the loopback API instead.
        now = time.time()
        if now - self._last_push < 0.22:
            return
        self._last_push = now
        if self.window is None:
            return
        try:
            snap = self.rt.snapshot()
            payload = json.dumps(snap, ensure_ascii=False)
            self.window.evaluate_js(f"window.__onState && window.__onState({payload})")
        except Exception:
            pass

    # ---------------------------------------------------------------- payloads
    def meta_payload(self) -> dict[str, Any]:
        return {
            "version": VERSION,
            "app_id": APP_ID,
            "data_dir": str(self.paths.root),
            "logs_dir": str(self.paths.logs),
            "config_path": str(self.paths.root / "config.json"),
            "ephemeral": self.paths.ephemeral,
            "hotkeys": self.hotkey_info,
            "tray_ok": bool(self.tray.ok) if self.tray else False,
            "tray_error": self.tray.error if self.tray else "",
            "hud_ok": self.hud.ok,
            "autostart": autostart.is_enabled(),
            "speech_voices": self._voices(),
            "python": sys.version.split()[0],
            "frozen": bool(getattr(sys, "frozen", False)),
        }

    def _voices(self) -> list[str]:
        try:
            return list(self.rt.speech.voices())
        except Exception:
            return []

    def boot_payload(self) -> dict[str, Any]:
        return {"config": self.rt.config.to_mapping(), "state": self.rt.snapshot(), "meta": self.meta_payload()}

    # ---------------------------------------------------------------- config
    def save_config(self, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            cfg = Config.from_mapping(payload)
            # basic structural guards that schema may not catch across dataclasses
            cfg.signal.port = max(0, min(65535, int(cfg.signal.port)))
            cfg.behavior.max_split = max(1, min(3, int(cfg.behavior.max_split)))
            errors = cfg.validate()
            if errors:
                return {"ok": False, "error": "；".join(str(e) for e in errors[:3])}
            for agent in cfg.agents:
                if not agent.id.strip():
                    return {"ok": False, "error": "智能体标识不能为空"}
            for app in cfg.apps:
                if not app.name.strip():
                    return {"ok": False, "error": "娱乐应用名称不能为空"}
            config_mod.save(cfg, self.paths.root)
            self.rt.apply_config(cfg)
            return {"ok": True, "config": cfg.to_mapping(), "state": self.rt.snapshot()}
        except Exception as exc:
            log.exception("保存配置失败")
            return {"ok": False, "error": str(exc)}

    def export_config(self) -> dict[str, Any]:
        try:
            out_dir = self.paths.root / "exports"
            out_dir.mkdir(parents=True, exist_ok=True)
            target = out_dir / f"aiwatch-config-{time.strftime('%Y%m%d-%H%M%S')}.json"
            target.write_text(json.dumps(self.rt.config.to_mapping(), ensure_ascii=False, indent=2), encoding="utf-8")
            return {"ok": True, "path": str(target), "message": f"已导出到 {target}"}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def set_autostart(self, enabled: bool) -> dict[str, Any]:
        ok, msg = autostart.apply(bool(enabled))
        if ok:
            cfg = self.rt.config
            cfg.startup.autorun = bool(enabled)
            try:
                config_mod.save(cfg, self.paths.root)
            except Exception:
                log.debug("autostart config save failed", exc_info=True)
        return {"ok": ok, "message": msg, "enabled": autostart.is_enabled()}

    # ---------------------------------------------------------------- actions
    def test_notification(self) -> dict[str, Any]:
        try:
            return self.rt.test_notification()
        except Exception as exc:
            log.exception("test notification failed")
            return {"ok": False, "error": str(exc)}

    def test_voice(self, text: str) -> dict[str, Any]:
        cfg = self.rt.config
        if not cfg.speech.enabled:
            return {"ok": False, "error": "语音播报当前已关闭，请先打开开关"}
        try:
            line = (text or "").strip() or "AI 任务已完成，等待下一条指令。"
            self.rt.speech.apply_config(cfg)
            outcome = self.rt.speech.probe_speak(line)
            if outcome.get("ok"):
                return {"ok": True, "message": "语音试听成功（SAPI 已播放）"}
            return {
                "ok": False,
                "fallback": bool(outcome.get("fallback")),
                "error": f"语音未播放成功：{outcome.get('error') or '未知错误'}；已改为系统提示音",
            }
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def get_candidates(self) -> list[dict[str, Any]]:
        try:
            from .ui.app_picker import collect_candidates

            items = collect_candidates(self.rt.config.agents)
            return [{"exe": c.exe_name, "title": c.title, "class_name": c.class_name, "window_count": c.window_count,
                     "pid": c.pid} for c in items]
        except Exception:
            log.exception("get candidates failed")
            return []

    def open_path(self, path: Path) -> dict[str, Any]:
        try:
            os.startfile(str(path))  # type: ignore[attr-defined]
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    # ---------------------------------------------------------------- WeChat
    def wechat_start(self) -> dict[str, Any]:
        bridge = self.rt.wechat.bridge
        res = bridge.call("login.start", timeout=35)
        if not res.get("ok"):
            return {"ok": False, "error": (res.get("error") or {}).get("message") or "生成二维码失败", "state": self.rt.wechat.status()}
        qr = str(res.get("qr") or bridge.state.get("qr") or "")
        return {"ok": True, "qr": qr, "png": _qr_png(qr), "state": self.rt.wechat.status()}

    def wechat_cancel(self) -> dict[str, Any]:
        self.rt.wechat.bridge.call("login.cancel", timeout=8)
        self.rt.wechat.bridge.state.update(qr="", login_status="idle")
        return {"ok": True, "state": self.rt.wechat.status()}

    def wechat_verify(self, code: str) -> dict[str, Any]:
        res = self.rt.wechat.bridge.call("login.verify", {"code": str(code)}, timeout=10)
        return {"ok": bool(res.get("ok")), "error": (res.get("error") or {}).get("message", ""), "state": self.rt.wechat.status()}

    def wechat_test(self) -> dict[str, Any]:
        res = self.rt.wechat.test()
        if not res.get("ok"):
            return {"ok": False, "error": (res.get("error") or {}).get("message") or "发送失败"}
        return {"ok": True, "message": "测试消息已发送，请在微信里查看"}

    def wechat_logout(self) -> dict[str, Any]:
        self.rt.wechat.bridge.call("login.cancel", timeout=8)
        res = self.rt.wechat.bridge.call("account.logout", timeout=15)
        self.rt.wechat.bridge.state.update(connected=False, configured=False, paired=False, user_masked="", account_id="", qr="", login_status="idle")
        ok = bool(res.get("ok"))
        if ok:
            # restart the bridge so boot behavior is clean
            self.rt.wechat.stop()
            self.rt.wechat.start()
        return {"ok": ok, "message": "已断开微信连接" if ok else ((res.get("error") or {}).get("message") or "断开失败")}

    # ---------------------------------------------------------------- window & tray
    def show_window(self, page: str = "") -> None:
        if self.edge is not None:
            self.edge.show_window(page)
            return
        try:
            if self.window is not None:
                self.window.show()
                if page:
                    self.window.evaluate_js(f"window.goPage && window.goPage({json.dumps(page)})")
        except Exception:
            log.exception("show_window failed")

    def hide_window(self) -> None:
        if self.edge is not None:
            self.edge.hide_window()
            return
        try:
            if self.window is not None:
                self.window.hide()
        except Exception:
            log.exception("hide_window failed")

    def toggle_maximize(self) -> None:
        if self.edge is not None:
            self.edge.toggle_maximize()
            return
        if self.window is None:
            return
        try:
            if self._maximized:
                self.window.restore()
            else:
                self.window.maximize()
            self._maximized = not self._maximized
        except Exception:
            pass

    def _on_closing(self) -> bool | None:
        if self._quitting:
            return True
        self.hide_window()
        return False

    def _build_tray(self) -> None:
        self.tray = TrayIcon(
            "AIWatch 2.0 · 任务守卫",
            on_open=lambda: self.show_window(),
            on_hide_apps=lambda: self.api.hide_entertainment(),
            on_restore_apps=lambda: self.rt.restore_previous(),
            on_settings=lambda: self.show_window("alerts"),
            on_test=lambda: self.api.test_notification(),
            on_mute=self._toggle_mute,
            on_quit=self.quit,
            on_mark_done=lambda: self.rt.mark_done(),
        )
        self.tray.start()

    def _toggle_mute(self) -> None:
        cfg = self.rt.config
        cfg.speech.enabled = not cfg.speech.enabled
        try:
            config_mod.save(cfg, self.paths.root)
            self.rt.apply_config(cfg)
            if self.tray:
                self.tray.set_muted(not cfg.speech.enabled)
        except Exception:
            log.exception("mute toggle failed")

    # ---------------------------------------------------------------- lifecycle
    def _after_start(self) -> None:
        self.rt.start()
        self.hud.start()
        self._build_tray()
        for label, text, cb in (
            ("accept", self.rt.config.behavior.hotkey_accept, lambda: self.show_window()),
            ("done", self.rt.config.behavior.hotkey_done, lambda: self.rt.mark_done()),
        ):
            hk = Hotkey(text, cb)
            ok = hk.start()
            self.hotkeys.append((label, hk))
            self.hotkey_info.append({"label": label, "text": text, "ok": ok, "error": hk.error})

    def quit(self) -> None:
        if self._quitting:
            return
        self._quitting = True
        try:
            for _, hk in self.hotkeys:
                try:
                    hk.stop()
                except Exception:
                    pass
            self.hud.stop()
            if self.tray:
                self.tray.stop()
            self.rt.stop()
            if self.edge is not None:
                self.edge.stop()
            if self.window:
                self.window.destroy()
        except Exception:
            log.exception("quit failed")

    def run(self) -> int:
        """Start the desktop shell.

        Default shell is the loopback-HTTP + Edge ``--app`` window (no .NET
        bridge).  Edge ships with Windows 10/11; if it cannot be found the
        app logs a clear error instead of falling into a dead .NET bridge.
        """
        from .ui.edge_ui import EdgeUi

        if not EdgeUi.available():
            log.critical("未找到 Microsoft Edge，无法打开 AIWatch 界面（Windows 10/11 应自带 Edge）")
            return 1
        self.edge = EdgeUi(self)
        return self.edge.run()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="AIWatch", description="AIWatch 2.0 — AI completion guard")
    parser.add_argument("--data-dir", default="")
    parser.add_argument("--minimized", action="store_true")
    parser.add_argument("--debug", action="store_true")
    parser.add_argument("--version", action="store_true")
    parser.add_argument("--console", action="store_true")
    args, _unknown = parser.parse_known_args(argv)
    if args.version:
        print(VERSION)
        return 0
    if args.data_dir:
        os.environ["AIWATCH2_HOME"] = str(Path(args.data_dir).expanduser().resolve())
    try:
        paths = resolve()
        paths.ensure()
    except Exception as exc:
        print(f"AIWatch 无法启动：{exc}", file=sys.stderr)
        return 2
    setup(paths.logs, console=args.console or bool(sys.stderr), level=logging.DEBUG if args.debug else logging.INFO)
    install_excepthook(logging.getLogger("aiwatch"))
    guard = SingleInstance()
    if guard.already_running:
        log.info("AIWatch 已在运行，正在唤起已有窗口")
        if not _activate_existing(paths):
            log.warning("已有 AIWatch 实例未响应，请查看右下角托盘图标")
        guard.release()
        return 0
    cfg = config_mod.load(paths.root)
    store = Store(paths.db)
    app = AppV2(paths, cfg, store, minimized=args.minimized or bool(cfg.startup.start_minimized), debug=args.debug)
    try:
        return app.run()
    except Exception:
        log.critical("AIWatch 启动失败\n%s", traceback.format_exc())
        try:
            (paths.logs / "crash.log").write_text(traceback.format_exc(), encoding="utf-8")
        except Exception:
            pass
        return 1
    finally:
        try:
            store.close()
        except Exception:
            pass
        try:
            guard.release()
        except Exception:
            pass


if __name__ == "__main__":
    raise SystemExit(main())
