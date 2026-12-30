"""应用装配与命令行入口。

启动顺序（每一步都可能失败，失败要能说清楚原因，不能白屏）：
1. 单实例锁 → 2. 数据目录/日志 → 3. 读配置 → 4. DB → 5. 界面 → 6. runtime（HTTP+worker）
→ 7. 托盘/热键 → 8. mainloop
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

from .core.config import load as load_config
from .core.config import save as save_config
from .services import autostart
from .services.instance import SingleInstance
from .services.log import install_excepthook, setup as setup_logging
from .services.paths import Paths, resolve
from .services.store import Store
from .adapters.uia_poll import UiaPoller
from .runtime import Runtime
from .ui.hotkey import Hotkey
from .ui.main_window import MainWindow
from .ui.tray import TrayIcon

log = logging.getLogger("aiwatch")


def _write_default_config(paths: Paths) -> None:
    from .core.config import Config

    try:
        cfg = load_config(paths.root)
        save_config(cfg, paths.root)
    except Exception:  # noqa: BLE001
        log.exception("初始化配置失败")


def build_runtime(window: MainWindow, config: Any, paths: Paths, store: Store) -> Runtime:
    runtime = Runtime(config, paths, store, hud=window.show_hud, on_change=window.schedule_refresh)
    return runtime


def run_selftest(paths: Paths) -> int:
    """无需界面的自检：配置/布局/HTTP 回环。打包后也能用来判断「是不是装坏了」。"""
    from .adapters.http_in import EventServer
    from .core.layout import columns
    from .core.models import Rect

    problems: list[str] = []
    cfg = load_config(paths.root)
    errors = cfg.validate()
    if errors:
        problems.append("配置校验: " + "; ".join(errors[:3]))
    work = Rect(0, 0, 1920, 1032)
    for count in (1, 2, 3):
        rects = columns(work, count)
        if len(rects) != count:
            problems.append(f"layout({count}) 返回 {len(rects)} 块")
        if rects and rects[-1].right != work.right:
            problems.append(f"layout({count}) 没铺满")
    received: list[dict[str, Any]] = []
    server = EventServer(token="selftest", sink=lambda payload: (received.append(payload) or (202, {"ok": True})))
    if not server.start():
        problems.append(f"HTTP 端口错误: {server.error}")
    else:
        import json
        import urllib.request

        request = urllib.request.Request(
            f"http://127.0.0.1:{server.port}/event",
            data=json.dumps({"source": "manual", "agent_id": "selftest", "kind": "done"}).encode("utf-8"),
            headers={"Authorization": "Bearer selftest", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=3) as response:
                body = json.loads(response.read().decode("utf-8"))
            if not body.get("ok"):
                problems.append("HTTP 回环返回异常")
            if len(received) != 1:
                problems.append("HTTP 回环没有送到 sink")
        except Exception as exc:  # noqa: BLE001
            problems.append(f"HTTP 回环失败: {exc}")
        finally:
            server.stop()

    if problems:
        for item in problems:
            print(f"[selftest] FAIL {item}")
        return 1
    print(f"[selftest] OK 数据目录={paths.root} 端口={cfg.signal.port} 语音={cfg.speech.enabled}")
    return 0


def _looks_volatile(root: Path) -> bool:
    try:
        return str(root).lower().startswith(str(Path(tempfile.gettempdir())).lower())
    except Exception:  # noqa: BLE001
        return False


def run_probe_agents(config: Any, paths: Paths) -> int:
    """--probe-agents：把「智能体规则 ↔ 真实窗口」的对应关系摊开来看。"""
    from .core.matching import _process_hit, _process_list, matches as rule_matches
    from .services.windows import enumerate_windows

    windows = [w for w in enumerate_windows() if w.visible]
    own = (sys.executable or "").rsplit("\\", 1)[-1].lower()
    print(f"[probe] 本程序 exe={own} 可见窗口={len(windows)} 数据目录={paths.root}")
    for agent in config.agents:
        hits = [w for w in windows if w.exe_name.lower() != own and rule_matches(agent, w)]
        patterns = _process_list(agent)
        proc_hits = [w for w in windows if w.exe_name.lower() != own and _process_hit(patterns, w.exe_name)]
        state = "完全命中" if hits else ("仅进程命中（标题对不上）" if proc_hits else "没命中")
        print(f"[probe] {agent.id} / {agent.name} adapter={agent.adapter} enabled={agent.enabled} -> {state}")
        print(f"        process={list(agent.process) or '(空)'} title_re={agent.title_re!r}")
        for window in (hits or proc_hits)[:5]:
            print(
                f"        hwnd={window.hwnd:#x} exe={window.exe_name} iconic={window.iconic} "
                f"title={window.title[:60]!r}"
            )
    grouped: dict[str, list[Any]] = {}
    for window in windows:
        grouped.setdefault(window.exe_name.lower(), []).append(window)
    print("[probe] 全部可见窗口（按进程分组）：")
    for exe, items in sorted(grouped.items()):
        sample = items[0].title[:50]
        print(f"        {exe}: {len(items)} 个，例如 {sample!r}")
    return 0


def _report_data_dir_failure(detail: str) -> None:
    """数据目录全不可写时给一条人能看懂的提示（而不是把 traceback 甩给用户）。"""
    message = (
        "AIWatch 找不到能写入的数据目录。\n\n"
        "常见原因：从受限的终端/沙箱里启动（例如某个 AI 工具的终端），"
        "或 %LOCALAPPDATA%\\AIWatch 被安全软件锁住。\n\n"
        "解决办法（任一）：\n"
        "1) 直接在资源管理器里双击 AIWatch.exe（不要从终端启动）\n"
        "2) 命令行加 --data-dir D:\\AIWatchData\n"
        "3) 设置环境变量 AIWATCH_HOME 指向可写目录\n\n"
        "详细尝试记录：\n" + detail
    )
    log.error(message)
    print(message, file=sys.stderr)
    try:
        import tkinter as tk
        from tkinter import messagebox

        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("AIWatch 无法启动", message)
        root.destroy()
    except Exception:  # noqa: BLE001 - 没有 GUI 就只打印
        pass


def run_diag(paths: Paths) -> int:
    """回答「为什么没有托盘图标 / 为什么连不上」这类问题，输出可直接粘给客服看。"""
    import platform
    import sys as _sys

    from . import __version__
    from .services import zcode_hook

    try:
        from .services.windows import enumerate_windows

        visible = [w for w in enumerate_windows() if w.visible and w.title]
        sample = [f"{w.exe_name} — {w.title[:40]}" for w in visible[:8]]
    except Exception as exc:  # noqa: BLE001
        sample = [f"枚举窗口失败: {exc}"]

    tray_info = TrayIcon.diagnose()
    ok, hook_msg = zcode_hook.status()
    print(f"[diag] AIWatch {__version__}")
    print(f"[diag] 平台={platform.platform()} python={_sys.version.split()[0]} frozen={getattr(_sys, 'frozen', False)}")
    from .services.paths import writable as _writable

    config_path = paths.root / "config.json"
    print(f"[diag] 数据目录={paths.root} 可写={_writable(paths.root)}")
    print(f"[diag] config.json 存在={config_path.exists()} db 存在={(paths.root / 'aiwatch.db').exists()}")
    print(f"[diag] 日志文件={paths.logs / 'aiwatch.log'} 可写={_writable(paths.logs)}")
    print(f"[diag] 托盘依赖={tray_info.get('has_tray')} pystray={tray_info.get('pystray')} pillow={tray_info.get('pillow')}")
    print(f"[diag] 托盘后端={tray_info.get('backend')}")
    tray_ok, tray_msg = TrayIcon.probe()
    print(f"[diag] 托盘实测={'可用' if tray_ok else '不可用'} {tray_msg}")
    print(f"[diag] ZCode 钩子={ok} {hook_msg}")
    print(f"[diag] 可见窗口 {len(sample)} 个示例：")
    for line in sample:
        print(f"[diag]   {line}")
    if not tray_info.get("has_tray"):
        print("[diag] 结论：pystray/Pillow 没打进包 → 托盘图标不会出现；关窗口会退化为最小化。")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="AIWatch", description="AI 任务完成守卫")
    parser.add_argument("--minimized", action="store_true", help="启动后直接缩到托盘")
    parser.add_argument("--console", action="store_true", help="日志同时输出到控制台")
    parser.add_argument("--selftest", "--self-test", dest="selftest", action="store_true", help="只做自检后退出（不显示界面）")
    parser.add_argument("--config", "--data-dir", dest="config", metavar="DIR", help="指定数据目录（默认 %LOCALAPPDATA%\\AIWatch）")
    parser.add_argument(
        "--zcode-hook",
        choices=["status", "install", "uninstall"],
        help="注册/卸载 ZCode 完成钩子后退出（不显示界面）",
    )
    parser.add_argument("--diag", action="store_true", help="打印诊断信息后退出（托盘/打包/数据目录）")
    parser.add_argument(
        "--probe-agents",
        action="store_true",
        help="列出每个智能体规则命中了哪些窗口（排查「不弹智能体窗口」）",
    )
    parser.add_argument("--version", action="store_true", help="打印版本")
    args = parser.parse_args(argv)

    if args.version:
        from . import __version__

        print(f"AIWatch {__version__}")
        return 0

    if args.config:
        import os

        os.environ["AIWATCH_HOME"] = str(Path(args.config).expanduser().resolve())
    try:
        paths = resolve()
        paths.ensure()
    except RuntimeError as exc:  # 所有候选目录都不可写
        _report_data_dir_failure(str(exc))
        return 2

    setup_logging(paths.logs, console=args.console or not getattr(sys, "frozen", False))
    install_excepthook(log)
    log.info("AIWatch 启动，数据目录 %s（临时=%s）", paths.root, paths.ephemeral)
    volatile_dir = (not paths.ephemeral) and _looks_volatile(paths.root)
    if volatile_dir:
        log.warning("数据目录 %s 在临时目录里：重启系统后配置和日志会丢", paths.root)
    if paths.ephemeral:
        log.warning("数据目录不可写，已退化为临时目录 %s：本次运行的配置与日志不会保留", paths.root)

    if args.zcode_hook:
        from .services import zcode_hook

        func = {
            "status": zcode_hook.status,
            "install": zcode_hook.install,
            "uninstall": zcode_hook.uninstall,
        }[args.zcode_hook]
        ok, msg = func()
        print(("[OK] " if ok else "[FAIL] ") + msg)
        return 0 if ok else 1

    if args.selftest:
        return run_selftest(paths)

    if args.probe_agents:
        return run_probe_agents(load_config(paths.root), paths)

    if args.diag:
        return run_diag(paths)

    # 冒烟/双开调试时可以换一个互斥体名字：AIWATCH_MUTEX_SUFFIX=-smoke
    instance = SingleInstance(os.environ.get("AIWATCH_MUTEX_SUFFIX", "").strip())
    if instance.already_running:
        log.warning("已有实例在运行，本次退出")
        try:
            from tkinter import messagebox

            messagebox.showinfo("AIWatch", "已经在运行了，看右下角托盘图标。")
        except Exception:  # noqa: BLE001
            pass
        return 2

    _write_default_config(paths)
    config = load_config(paths.root)
    store = Store(paths.db)

    window = MainWindow(config, paths, store)
    if volatile_dir:
        window.log_line(f"⚠ 数据目录在临时目录（{paths.root}），重启后配置会丢")
    if getattr(paths, "ephemeral", False):
        window.log_line(f"⚠ 数据目录不可写，已临时用 {paths.root}；本次配置/日志不会保留")
        window.after(
            1200,
            lambda: window.banner(
                "数据目录不可写：这次的配置和日志只在内存里", level="warn"
            )
            if hasattr(window, "banner")
            else None,
        )
    runtime = build_runtime(window, config, paths, store)

    def post(callback: Any) -> None:
        try:
            window.after(0, callback)
        except Exception:  # noqa: BLE001
            pass

    def do_test() -> None:
        from tkinter import messagebox

        result = runtime.demo() if hasattr(runtime, "demo") else {}
        agents = result.get("agents") or []
        problems: list[str] = []
        for item in agents:
            actions = ", ".join(item.get("actions") or []) or "（无动作）"
            errors = "；".join(item.get("errors") or [])
            window.log_line(
                f"测试 · {item.get('display') or item.get('agent_id')}: {item.get('transition')} → {actions}"
                + (f" ✗ {errors}" if errors else "")
            )
            if any(action.startswith("minimize:0/") for action in item.get("actions") or []):
                problems.append("娱乐 App 一个都没命中")
            if any(
                action.startswith(("focus:denied", "focus:none", "focus:error"))
                for action in item.get("actions") or []
            ):
                problems.append("系统拒绝了切前台（Windows 限制，任务栏已闪烁）")

        diag = result.get("diagnostics") or {}
        if diag:
            window.log_line("娱乐 App 命中：" + ("，".join(diag.get("entertainment_hits") or []) or "（没有勾选）"))
            window.log_line("智能体窗口命中：" + ("，".join(diag.get("agent_hits") or []) or "（没有配置智能体）"))
            window.log_line(f"当前有 {diag.get('visible_windows', 0)} 个可见窗口")
            if not diag.get("minimize_on_complete"):
                problems.append("「行为 › 完成时收起娱乐 App」没勾选")
            if not diag.get("focus_on_complete"):
                problems.append("「行为 › 完成时弹到最前」没勾选")

        if problems:
            samples = "\n".join(f"· {line}" for line in (diag.get("sample_windows") or [])[:8])
            messagebox.showwarning(
                "测试跑完了，但有地方没生效",
                "\n".join(f"· {item}" for item in dict.fromkeys(problems))
                + "\n\n当前可见窗口：\n"
                + (samples or "（没枚举到窗口）")
                + "\n\n建议：设置 › 娱乐 App ›「从运行中的程序选择…」重新勾一次，"
                "然后点「测试匹配」看命中几个。",
                parent=window,
            )
        else:
            window.log_line("测试通知已发送：动作全部命中")

    def do_hide_apps() -> None:
        presets = config.selected_apps()
        if not presets:
            window.log_line("没有勾选娱乐 App，去设置里选。请先到 设置 › 娱乐 App 勾选")
            return
        outcome = runtime.entertainment.minimize_all(presets)
        window.log_line(f"手工收起娱乐 App：{outcome.get('minimized', 0)}/{outcome.get('targets', 0)}")

    def do_restore_apps() -> None:
        from .services import placement

        window.log_line(f"恢复上次收起：{runtime.entertainment.restore_last()} 个窗口")

    def do_mute() -> None:
        config.speech.enabled = not config.speech.enabled
        runtime.apply_config(config)
        tray.set_muted(not config.speech.enabled)
        window.log_line("语音已切换为%s" % ("开" if config.speech.enabled else "静音"))

    def do_focus_agent() -> None:
        sessions = runtime.snapshot().get("sessions") or []
        if not sessions:
            window.log_line("还没有智能体会话")
            return
        from .services import windows as win_svc

        latest = sessions[0]
        target = runtime.resolve_window(latest.get("agent_id", ""))
        if target is None:
            window.log_line(f"没找到 {latest.get('display')} 的窗口")
            return
        if not win_svc.set_foreground(target.hwnd):
            win_svc.flash_taskbar(target.hwnd)
        window.hide_to_tray()

    def do_mark_done() -> None:
        """Ctrl+Alt+F10：把「当前前台智能体」标记为已完成（Trae/ChatGPT 这类没 hook 的用得上）。"""
        result = runtime.mark_done()
        if not result.get("ok", False):
            window.log_line(f"标记完成失败：{result.get('error', '未知原因')}")
            return
        window.log_line(f"已把 {result.get('agent_id', '')} 标记为完成")

    hotkeys: list[Hotkey] = []

    def do_quit() -> None:
        log.info("退出中…")
        for item in hotkeys:
            try:
                item.stop()
            except Exception:  # noqa: BLE001
                pass
        try:
            poller.stop()
        except Exception:  # noqa: BLE001
            pass
        try:
            tray.stop()
        except Exception:  # noqa: BLE001
            pass
        try:
            runtime.stop()
        except Exception:  # noqa: BLE001
            log.exception("停止 runtime 失败")
        try:
            store.close()
        except Exception:  # noqa: BLE001
            pass
        instance.release()
        window.shutdown()

    window.on_settings = window.open_settings
    window.on_quit = do_quit
    window.on_hide_apps = lambda: post(do_hide_apps)
    window.on_restore_apps = lambda: post(do_restore_apps)
    window.on_test = lambda: post(do_test)
    window.on_focus_agent = lambda: post(do_focus_agent)
    window.shutdown_hook = do_quit  # type: ignore[attr-defined]

    poller = UiaPoller(runtime, config)
    runtime.poller = poller  # apply_config 时由 runtime 转调

    window.attach_runtime(runtime)
    if runtime.start():
        window.log_line(f"事件接口已就绪：http://127.0.0.1:{runtime.http.port}/event")
    else:
        window.log_line("HTTP 事件接口没起来，仍可用热键和托盘操作")

    tray = TrayIcon(
        title="AIWatch · AI 任务守卫",
        on_open=lambda: post(window.show_panel),
        on_hide_apps=lambda: post(do_hide_apps),
        on_restore_apps=lambda: post(do_restore_apps),
        on_settings=lambda: post(window.open_settings),
        on_test=lambda: post(do_test),
        on_mute=lambda: post(do_mute),
        on_mark_done=lambda: post(do_mark_done),
        on_quit=lambda: post(do_quit),
    )
    window.tray_available = tray.start()  # type: ignore[attr-defined]
    if window.tray_available:
        window.log_line("托盘图标已就绪，关窗口不退出")
    else:
        window.log_line(f"托盘图标不可用（{tray.error or '未知原因'}）：关窗口只会最小化到任务栏。")
        log.warning("托盘不可用: %s", tray.error)

    if config.signal.poll_enabled and config.signal.uia_enabled:
        if poller.start():
            window.log_line("UIA 轮询已开启（生成中→等待输入 自动判定完成）")
        else:
            window.log_line(f"UIA 轮询没起来：{poller.error}")

    hotkey = Hotkey(config.behavior.hotkey_accept, lambda: post(window.show_panel))
    if hotkey.start():
        hotkeys.append(hotkey)
    else:
        window.log_line(f"热键 {config.behavior.hotkey_accept} 不可用：{hotkey.error}")

    hotkey_done = Hotkey(config.behavior.hotkey_done, lambda: post(do_mark_done))
    if hotkey_done.start():
        hotkeys.append(hotkey_done)
    else:
        window.log_line(f"热键 {config.behavior.hotkey_done} 不可用：{hotkey_done.error}")

    if config.startup.autorun:
        autostart.apply(True)

    if args.minimized or config.startup.start_minimized:
        window.after(600, window.hide_to_tray)

    try:
        window.mainloop()
    finally:
        log.info("主循环结束")
    return 0


def entry() -> None:  # console_scripts 入口
    sys.exit(main())
