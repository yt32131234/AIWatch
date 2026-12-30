"""主面板：一眼看清「谁在干活、干完了没有、我该不该回去」。

布局：
┌───────────────────────────────────────────────┐
│ AIWatch   状态灯  监听端口         [设置][收起] │
│ ┌ 大状态卡：守护中 / 2 个待确认 / 今日完成 5 ┐   │
│ ├ 智能体会话（左，卡片列表） │ 娱乐 App + 动作 │   │
│ └ 底部：热键提示 · Token 复制 · 版本 ─────────┘   │
└───────────────────────────────────────────────┘
"""

from __future__ import annotations

import logging
import tkinter as tk
from tkinter import messagebox, ttk
from typing import Any, Callable

from . import theme
from .hud import FloatingHUD
from .theme import BG, CHIP, ERR, LINE, OK, SURFACE, SURFACE_ALT, TEXT, TEXT_DIM, TEXT_FAINT, WARN, ACCENT
from ..core.config import Config
from ..services.paths import Paths
from ..services.store import Store

log = logging.getLogger(__name__)


class MainWindow(tk.Tk):
    def __init__(
        self,
        config: Config,
        paths: Paths,
        store: Store,
        on_settings: Callable[[], None] | None = None,
        on_quit: Callable[[], None] | None = None,
        on_hide_apps: Callable[[], None] | None = None,
        on_restore_apps: Callable[[], None] | None = None,
        on_test: Callable[[], None] | None = None,
        on_focus_agent: Callable[[], None] | None = None,
    ) -> None:
        super().__init__()
        self.config_data = config
        self.paths = paths
        self.store = store
        self.runtime = None  # type: ignore[assignment]
        self.on_settings = on_settings
        self.on_quit = on_quit
        self.on_hide_apps = on_hide_apps
        self.on_restore_apps = on_restore_apps
        self.on_test = on_test
        self.on_focus_agent = on_focus_agent
        self.f = theme.apply(self)
        self._refresh_job: str | None = None
        self._activity: list[str] = []
        self._quitting = False

        self.title("AIWatch · AI 任务守卫")
        self.configure(bg=BG)
        self.geometry("1000x700")
        self.minsize(880, 620)
        try:
            self.iconbitmap(default="")
        except tk.TclError:
            pass

        self._build()
        self.hud = FloatingHUD(
            self,
            on_click=self.show_panel,
            on_double_click=lambda: self.on_focus_agent and self.on_focus_agent(),
            seconds=config.behavior.hud_seconds,
        )
        self.protocol("WM_DELETE_WINDOW", self.hide_to_tray)
        self.bind("<Control-comma>", lambda _event: self.open_settings())

    # ------------------------------------------------------------ 构建
    def _build(self) -> None:
        self._build_header()
        self._build_hero()
        self._build_body()
        self._build_footer()

    def _build_header(self) -> None:
        header = tk.Frame(self, bg=BG)
        header.pack(fill="x", padx=22, pady=(18, 8))
        left = tk.Frame(header, bg=BG)
        left.pack(side="left")
        tk.Label(left, text="AIWatch", bg=BG, fg=TEXT, font=self.f["title"]).pack(anchor="w")
        tk.Label(
            left,
            text="AI 干完活的那一秒，把你从抖音里捞回来",
            bg=BG,
            fg=TEXT_FAINT,
            font=self.f["small"],
        ).pack(anchor="w", pady=(2, 0))

        right = tk.Frame(header, bg=BG)
        right.pack(side="right")
        self.dot = tk.Label(right, text="●", bg=BG, fg=TEXT_FAINT, font=self.f["body"])
        self.dot.pack(side="left", padx=(0, 6))
        self.status_label = tk.Label(right, text="正在启动…", bg=BG, fg=TEXT_DIM, font=self.f["small"])
        self.status_label.pack(side="left", padx=(0, 14))
        ttk.Button(right, text="设置", style="TButton", command=self.open_settings).pack(side="left", padx=4)
        ttk.Button(right, text="收起", style="Ghost.TButton", command=self.hide_to_tray).pack(side="left")

    def _build_hero(self) -> None:
        card = tk.Frame(self, bg=SURFACE, highlightbackground=LINE, highlightthickness=1)
        card.pack(fill="x", padx=22, pady=8)
        self.hero_accent = tk.Frame(card, bg=ACCENT, width=5)
        self.hero_accent.pack(side="left", fill="y")
        inner = tk.Frame(card, bg=SURFACE, padx=20, pady=16)
        inner.pack(side="left", fill="both", expand=True)

        top = tk.Frame(inner, bg=SURFACE)
        top.pack(fill="x")
        self.hero_text = tk.Label(top, text="守护中", bg=SURFACE, fg=TEXT, font=self.f["hero"])
        self.hero_text.pack(side="left")
        self.hero_badge = tk.Label(
            top, text="等待任务", bg=CHIP, fg=TEXT_DIM, font=self.f["chip"], padx=10, pady=4
        )
        self.hero_badge.pack(side="left", padx=(16, 0), pady=(8, 0))

        self.hero_sub = tk.Label(
            inner,
            text="正在监听本地事件…",
            bg=SURFACE,
            fg=TEXT_DIM,
            font=self.f["small"],
            anchor="w",
            justify="left",
        )
        self.hero_sub.pack(fill="x", pady=(6, 12))

        buttons = tk.Frame(inner, bg=SURFACE)
        buttons.pack(fill="x")
        ttk.Button(buttons, text="发送测试通知", style="Accent.TButton", command=self._test_click).pack(side="left")
        ttk.Button(buttons, text="收起娱乐 App", style="TButton", command=self._hide_apps_click).pack(side="left", padx=8)
        ttk.Button(buttons, text="恢复上次收起", style="Ghost.TButton", command=self._restore_apps_click).pack(side="left")
        ttk.Button(buttons, text="打开配置", style="Ghost.TButton", command=self.open_settings).pack(side="right")

    def _build_body(self) -> None:
        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True, padx=22, pady=(4, 8))

        left = tk.Frame(body, bg=BG)
        left.pack(side="left", fill="both", expand=True)
        tk.Label(left, text="智能体会话", bg=BG, fg=TEXT_DIM, font=self.f["h2"]).pack(anchor="w", pady=(0, 6))

        wrap = tk.Frame(left, bg=BG)
        wrap.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(wrap, bg=BG, highlightthickness=0)
        scroll = ttk.Scrollbar(wrap, orient="vertical", command=self.canvas.yview, style="Vertical.TScrollbar")
        self.canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.session_frame = tk.Frame(self.canvas, bg=BG)
        self._canvas_window = self.canvas.create_window((0, 0), window=self.session_frame, anchor="nw")
        self.session_frame.bind(
            "<Configure>", lambda _e: self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        )
        self.canvas.bind("<Configure>", self._on_canvas_resize)
        self.canvas.bind_all("<MouseWheel>", self._on_wheel)

        right = tk.Frame(body, bg=BG, width=310)
        right.pack(side="right", fill="y", padx=(16, 0))
        right.pack_propagate(False)

        tk.Label(right, text="本次会收起的娱乐 App", bg=BG, fg=TEXT_DIM, font=self.f["h2"]).pack(anchor="w", pady=(0, 6))
        self.apps_frame = tk.Frame(right, bg=BG)
        self.apps_frame.pack(fill="x")

        tk.Label(right, text="最近动作", bg=BG, fg=TEXT_DIM, font=self.f["h2"]).pack(anchor="w", pady=(14, 6))
        activity_wrap = tk.Frame(right, bg=SURFACE, highlightbackground=LINE, highlightthickness=1)
        activity_wrap.pack(fill="both", expand=True)
        self.activity = tk.Text(
            activity_wrap,
            bg=SURFACE,
            fg=TEXT_DIM,
            font=self.f["mono_small"],
            borderwidth=0,
            highlightthickness=0,
            wrap="word",
            padx=10,
            pady=8,
            height=9,
            state="disabled",
        )
        self.activity.pack(fill="both", expand=True)

    def _build_footer(self) -> None:
        footer = tk.Frame(self, bg=BG)
        footer.pack(fill="x", padx=22, pady=(0, 14))
        self.footer_left = tk.Label(
            footer,
            text="就绪",
            bg=BG,
            fg=TEXT_FAINT,
            font=self.f["tiny"],
            anchor="w",
        )
        self.footer_left.pack(side="left")
        ttk.Button(footer, text="复制 Token", style="Ghost.TButton", command=self._copy_token).pack(side="right")
        ttk.Button(footer, text="打开日志目录", style="Ghost.TButton", command=self._open_logs).pack(side="right", padx=6)

    # ------------------------------------------------------------ 绑定 runtime
    def attach_runtime(self, runtime: Any) -> None:
        self.runtime = runtime
        self.refresh()
        self.after(200, self._refresh_loop)
        port = getattr(runtime.http, "port", 0) or self.config_data.signal.port
        self.log_line(f"监听端口 {port} · 数据目录 {self.paths.root}")
        if runtime.http.error:
            self.log_line(f"[错误] {runtime.http.error}")

    # ------------------------------------------------------------ 刷新
    def _refresh_loop(self) -> None:
        self._refresh_job = None
        if self._quitting:
            return
        self.refresh()
        self._refresh_job = self.after(2000, self._refresh_loop)

    def schedule_refresh(self) -> None:
        try:
            self.after(60, self.refresh)
        except tk.TclError:
            pass

    def refresh(self) -> None:
        runtime = self.runtime
        if runtime is None:
            return
        try:
            snapshot = runtime.snapshot()
        except Exception as exc:  # noqa: BLE001
            log.exception("读取状态失败")
            self.footer_left.configure(text=f"读取状态失败: {exc}", fg=ERR)
            return
        sessions = snapshot.get("sessions") or []
        done = snapshot.get("done_count", 0)
        pending = snapshot.get("pending_count", 0)
        port = snapshot.get("port", 0)

        if pending:
            self.hero_text.configure(text=f"{pending} 个任务等你确认", fg=WARN)
            self.hero_accent.configure(bg=WARN)
            self.hero_badge.configure(text="待确认", bg="#3A2A0C", fg=WARN)
        elif done:
            self.hero_text.configure(text=f"{done} 个任务已完成", fg=OK)
            self.hero_accent.configure(bg=OK)
            self.hero_badge.configure(text="已回到桌面", bg="#0E2E24", fg=OK)
        else:
            self.hero_text.configure(text="守护中", fg=TEXT)
            self.hero_accent.configure(bg=ACCENT)
            self.hero_badge.configure(text="等待任务", bg=CHIP, fg=TEXT_DIM)

        hitl = snapshot.get("hitl_mode") or ""
        self.hero_sub.configure(
            text=f"监听 http://127.0.0.1:{port}/event · HITL={hitl} · 会话 {len(sessions)} 个 · "
            f"娱乐 App {len(self.config_data.selected_apps())} 个"
        )

        if snapshot.get("bind_error"):
            self.dot.configure(fg=ERR)
            self.status_label.configure(text="端口绑定失败", fg=ERR)
        else:
            self.dot.configure(fg=OK)
            self.status_label.configure(text=f"保护中 · 端口 {port}", fg=TEXT_DIM)

        self._render_sessions(sessions)
        self._render_apps()
        self.footer_left.configure(
            text=f"热键 {self.config_data.behavior.hotkey_accept} 打开面板 · "
            f"Ctrl+, 打开设置 · 数据 {self.paths.root}",
            fg=TEXT_FAINT,
        )

    def _on_canvas_resize(self, event: tk.Event) -> None:
        self.canvas.itemconfigure(self._canvas_window, width=event.width)

    def _on_wheel(self, event: tk.Event) -> None:
        try:
            self.canvas.yview_scroll(int(-event.delta / 120), "units")
        except tk.TclError:
            pass

    def _render_sessions(self, sessions: list[dict[str, Any]]) -> None:
        for child in self.session_frame.winfo_children():
            child.destroy()
        if not sessions:
            empty = tk.Frame(self.session_frame, bg=SURFACE, highlightbackground=LINE, highlightthickness=1)
            empty.pack(fill="x", pady=4)
            tk.Label(
                empty,
                text="还没有智能体事件。\n\n"
                "• 点「发送测试通知」先看效果\n"
                "• 让智能体在收尾时执行：curl 事件接口（见 README 的 5 行接法）\n"
                "• 也可以在设置里开启轮询估算，零改动兜底",
                bg=SURFACE,
                fg=TEXT_FAINT,
                font=self.f["small"],
                justify="left",
                anchor="w",
                padx=16,
                pady=14,
            ).pack(fill="x")
            return

        for item in sessions:
            state = item.get("state", "idle")
            color = theme.state_color(state)
            card = tk.Frame(self.session_frame, bg=SURFACE, highlightbackground=LINE, highlightthickness=1)
            card.pack(fill="x", pady=4)
            bar = tk.Frame(card, bg=color, width=4)
            bar.pack(side="left", fill="y")
            inner = tk.Frame(card, bg=SURFACE, padx=14, pady=10)
            inner.pack(side="left", fill="both", expand=True)

            head = tk.Frame(inner, bg=SURFACE)
            head.pack(fill="x")
            tk.Label(head, text=item.get("display") or item.get("agent_id", "?"), bg=SURFACE, fg=TEXT, font=self.f["h2"]).pack(side="left")
            tk.Label(
                head,
                text=theme.state_text(state),
                bg=color,
                fg="#0B0E14",
                font=self.f["tiny"],
                padx=8,
                pady=2,
            ).pack(side="left", padx=(10, 0))
            if item.get("last_source"):
                tk.Label(head, text=f"via {item['last_source']}", bg=SURFACE, fg=TEXT_FAINT, font=self.f["tiny"]).pack(side="left", padx=(8, 0))
            tk.Label(
                head,
                text=f"第 {item.get('turn_no', 0)} 轮",
                bg=SURFACE,
                fg=TEXT_FAINT,
                font=self.f["tiny"],
            ).pack(side="right")

            summary = (item.get("summary") or "").strip()
            if summary:
                tk.Label(
                    inner,
                    text=summary[:160],
                    bg=SURFACE,
                    fg=TEXT_DIM,
                    font=self.f["small"],
                    anchor="w",
                    justify="left",
                    wraplength=520,
                ).pack(fill="x", pady=(6, 0))

            if state == "pending":
                actions = tk.Frame(inner, bg=SURFACE)
                actions.pack(fill="x", pady=(8, 0))
                ttk.Button(
                    actions,
                    text="确认已完成",
                    style="Accent.TButton",
                    command=lambda i=item: self._confirm(i),
                ).pack(side="left")
                ttk.Button(
                    actions,
                    text="还没完",
                    style="Ghost.TButton",
                    command=lambda i=item: self._reject(i),
                ).pack(side="left", padx=6)

    def _render_apps(self) -> None:
        for child in self.apps_frame.winfo_children():
            child.destroy()
        presets = self.config_data.selected_apps()
        if not presets:
            tk.Label(
                self.apps_frame,
                text="（未选择）到 设置 › 娱乐 App 勾选抖音等",
                bg=BG,
                fg=TEXT_FAINT,
                font=self.f["small"],
                anchor="w",
            ).pack(fill="x")
            return
        row = tk.Frame(self.apps_frame, bg=BG)
        row.pack(fill="x")
        for index, preset in enumerate(presets[:8]):
            chip = tk.Label(
                row,
                text=preset.name or preset.id,
                bg=SURFACE_ALT,
                fg=TEXT,
                font=self.f["chip"],
                padx=10,
                pady=4,
            )
            chip.grid(row=index // 2, column=index % 2, sticky="w", padx=(0, 6), pady=3)

    # ------------------------------------------------------------ 动作
    def _confirm(self, item: dict[str, Any]) -> None:
        if self.runtime is None:
            return
        result = self.runtime.confirm(item.get("agent_id", ""), item.get("session_id", ""))
        self.log_line(f"确认 {item.get('display')}: {result.get('transition')}")
        self.refresh()

    def _reject(self, item: dict[str, Any]) -> None:
        if self.runtime is None:
            return
        result = self.runtime.reject(item.get("agent_id", ""), item.get("session_id", ""))
        self.log_line(f"驳回 {item.get('display')}: {result.get('transition')}")
        self.refresh()

    def _test_click(self) -> None:
        if self.on_test is not None:
            self.on_test()

    def _hide_apps_click(self) -> None:
        if self.on_hide_apps is not None:
            self.on_hide_apps()

    def _restore_apps_click(self) -> None:
        if self.on_restore_apps is not None:
            self.on_restore_apps()

    def _copy_token(self) -> None:
        token = self.config_data.signal.token
        self.clipboard_clear()
        self.clipboard_append(token)
        self.log_line("Token 已复制到剪贴板（对外只给本机用，别发群里）")

    def _open_logs(self) -> None:
        import os

        try:
            os.startfile(str(self.paths.logs))  # noqa: S606 - Windows 打开目录
        except OSError as exc:
            messagebox.showerror("打不开", f"{self.paths.logs}\n{exc}")

    def open_settings(self) -> None:
        from .settings_window import SettingsWindow

        SettingsWindow(self)

    # ------------------------------------------------------------ 配置热更新
    def apply_config(self, config: Config) -> None:
        self.config_data = config
        try:
            self.hud.seconds = config.behavior.hud_seconds
        except Exception:  # noqa: BLE001
            pass
        if self.runtime is not None:
            self.runtime.apply_config(config)
        self.refresh()
        self.log_line("设置已保存并应用")

    # ------------------------------------------------------------ HUD / 日志
    def show_hud(self, text: str, level: str = "alert") -> None:
        self.hud.show(text, level)

    def log_line(self, text: str) -> None:
        import datetime

        stamp = datetime.datetime.now().strftime("%H:%M:%S")
        self._activity.append(f"{stamp}  {text}")
        self._activity = self._activity[-80:]
        if not hasattr(self, "activity"):
            return
        self.activity.configure(state="normal")
        self.activity.delete("1.0", "end")
        self.activity.insert("end", "\n".join(self._activity))
        self.activity.see("end")
        self.activity.configure(state="disabled")

    # ------------------------------------------------------------ 窗口行为
    def show_panel(self) -> None:
        try:
            self.deiconify()
            self.lift()
            self.attributes("-topmost", True)
            self.after(400, lambda: self.attributes("-topmost", False))
            self.focus_force()
        except tk.TclError:
            pass

    def hide_to_tray(self) -> None:
        """收起到托盘；托盘不可用时退化为最小化，绝不把应用变成"找不到的进程"。"""
        if getattr(self, "tray_available", True):
            try:
                self.withdraw()
            except tk.TclError:
                pass
            self.log_line("已收起到托盘，后台继续守护")
            return
        try:
            self.iconify()
        except tk.TclError:
            pass
        self.log_line("托盘图标不可用，已最小化到任务栏（设置 → 关于 可查看诊断）")

    def shutdown(self) -> None:
        self._quitting = True
        if self._refresh_job is not None:
            try:
                self.after_cancel(self._refresh_job)
            except (tk.TclError, ValueError):
                pass
            self._refresh_job = None
        try:
            self.destroy()
        except tk.TclError:
            pass
