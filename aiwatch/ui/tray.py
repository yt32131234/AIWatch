"""托盘图标（pystray + Pillow）。没有 pystray 时静默降级为「无托盘」模式。"""

from __future__ import annotations

import logging
import threading
import time
from typing import Callable

log = logging.getLogger(__name__)

try:  # pragma: no cover - 依赖环境
    import pystray
    from PIL import Image, ImageDraw

    HAS_TRAY = True
except Exception:  # noqa: BLE001
    pystray = None  # type: ignore[assignment]
    Image = None  # type: ignore[assignment]
    ImageDraw = None  # type: ignore[assignment]
    HAS_TRAY = False

# pystray 在创建托盘窗口后会调用 ChangeWindowMessageFilterEx 以接收
# WM_TASKBARCREATED。某些受限令牌/沙箱会话里该调用返回 ERROR_ACCESS_DENIED
# 并被 pystray 当作致命错误，导致托盘线程直接退出。这个调用对非提权进程
# 本来就是可选优化；失败时吞掉即可，托盘图标仍能创建并工作。
if HAS_TRAY:  # pragma: no cover - 仅 Windows 托盘环境
    try:
        import pystray._util.win32 as _pystray_win32_util  # type: ignore[attr-defined]

        _pystray_win32_util.ChangeWindowMessageFilterEx = lambda *args, **kwargs: True
    except Exception:  # noqa: BLE001
        pass


def make_icon(size: int = 64, done: int = 0):
    """画一个青底 + 白色对勾的图标；有完成任务时右上角加个琥珀点。"""
    if not HAS_TRAY:
        return None
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle([2, 2, size - 2, size - 2], radius=14, fill=(11, 14, 20, 255), outline=(56, 189, 248, 255), width=3)
    draw.line([(size * 0.28, size * 0.52), (size * 0.44, size * 0.68), (size * 0.74, size * 0.34)], fill=(56, 189, 248, 255), width=6, joint="curve")
    if done:
        draw.ellipse([size - 20, 2, size - 4, 18], fill=(245, 165, 36, 255))
    return image


class TrayIcon:
    def __init__(
        self,
        title: str,
        on_open: Callable[[], None],
        on_hide_apps: Callable[[], None],
        on_restore_apps: Callable[[], None],
        on_settings: Callable[[], None],
        on_test: Callable[[], None],
        on_mute: Callable[[], None],
        on_quit: Callable[[], None],
        on_mark_done: Callable[[], None] | None = None,
    ) -> None:
        self.title = title
        self.callbacks = {
            "open": on_open,
            "hide_apps": on_hide_apps,
            "restore_apps": on_restore_apps,
            "settings": on_settings,
            "test": on_test,
            "mute": on_mute,
            "mark_done": on_mark_done or (lambda: None),
            "quit": on_quit,
        }
        self._icon = None
        self._thread: threading.Thread | None = None
        self.muted = False
        self.ok = False
        self.error = ""

    @property
    def available(self) -> bool:
        return HAS_TRAY

    def start(self) -> bool:
        if not HAS_TRAY:
            self.error = "pystray/Pillow 没有随程序打包进来"
            log.warning("托盘不可用：%s（窗口将改为最小化而不是隐藏）", self.error)
            return False
        menu = pystray.Menu(
            pystray.MenuItem("打开面板", lambda: self._call("open"), default=True),
            pystray.MenuItem("收起娱乐 App", lambda: self._call("hide_apps")),
            pystray.MenuItem("恢复上次收起", lambda: self._call("restore_apps")),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(lambda item: "语音：已静音" if self.muted else "语音：开", lambda: self._call("mute")),
            pystray.MenuItem("标记当前完成", lambda: self._call("mark_done")),
            pystray.MenuItem("发送测试通知", lambda: self._call("test")),
            pystray.MenuItem("设置…", lambda: self._call("settings")),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("退出 AIWatch", lambda: self._call("quit")),
        )
        try:
            self._icon = pystray.Icon("AIWatch", make_icon(64), self.title, menu)
        except Exception as exc:  # noqa: BLE001
            self.error = f"{type(exc).__name__}: {exc}"
            log.exception("托盘图标创建失败")
            self._icon = None
            return False

        def _run() -> None:
            try:
                self._icon.run()  # type: ignore[union-attr]
            except Exception as exc:  # noqa: BLE001 - 线程里的异常必须记下来，否则图标没了都不知道
                self.error = f"{type(exc).__name__}: {exc}"
                log.exception("托盘图标线程异常退出")

        self._thread = threading.Thread(target=_run, name="TrayIcon", daemon=True)
        self._thread.start()

        # 关键：pystray 的 run() 是在线程里建窗口 + Shell_NotifyIcon，
        # 「构造成功」不等于「图标真的出现了」。等它 visible 或线程死掉再下结论。
        deadline = time.monotonic() + 2.5
        while time.monotonic() < deadline:
            if self._thread is not None and not self._thread.is_alive():
                break
            if bool(getattr(self._icon, "visible", False)):
                self.ok = True
                self.error = ""
                log.info("托盘图标已出现（pystray %s）", getattr(pystray, "__version__", "?"))
                return True
            time.sleep(0.05)

        if bool(getattr(self._icon, "visible", False)):
            self.ok = True
            self.error = ""
            return True

        self.ok = False
        self.error = self.error or "图标没有出现在通知区域（可能是桌面/任务栏被替换或权限受限）"
        log.warning("托盘图标没有成功出现：%s", self.error)
        try:
            self._icon.stop()
        except Exception:  # noqa: BLE001
            pass
        self._icon = None
        return False

    @staticmethod
    def probe(timeout: float = 2.5) -> tuple[bool, str]:
        """真的试着放一个图标上去，再收回来——`--diag` 用，能直接回答「托盘到底行不行」。"""
        if not HAS_TRAY:
            return False, "pystray/Pillow 没有随程序打包进来"
        tray = TrayIcon(
            "AIWatch 自检",
            on_open=lambda: None,
            on_hide_apps=lambda: None,
            on_restore_apps=lambda: None,
            on_settings=lambda: None,
            on_test=lambda: None,
            on_mute=lambda: None,
            on_quit=lambda: None,
        )
        ok = tray.start()
        message = "" if ok else tray.error
        tray.stop()
        return ok, message

    @staticmethod
    def diagnose() -> dict[str, object]:
        info: dict[str, object] = {
            "has_tray": HAS_TRAY,
            "pystray": (getattr(pystray, "__version__", None) or "unknown") if pystray else None,
        }
        try:
            from PIL import __version__ as pil_version

            info["pillow"] = pil_version
        except Exception:  # noqa: BLE001
            info["pillow"] = None
        try:
            import pystray._win32 as backend  # type: ignore[attr-defined]

            info["backend"] = getattr(backend, "__file__", "builtin")
        except Exception as exc:  # noqa: BLE001
            info["backend"] = f"不可用: {exc}"
        return info

    def _call(self, name: str) -> None:
        callback = self.callbacks.get(name)
        if callback is not None:
            try:
                callback()
            except Exception:  # noqa: BLE001
                log.exception("托盘菜单回调异常: %s", name)

    def set_muted(self, muted: bool) -> None:
        self.muted = muted
        if self._icon is not None:
            try:
                self._icon.update_menu()
            except Exception:  # noqa: BLE001
                pass

    def stop(self) -> None:
        if self._icon is not None:
            try:
                self._icon.stop()
            except Exception:  # noqa: BLE001
                pass
            self._icon = None
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._thread = None
