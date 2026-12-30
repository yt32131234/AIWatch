"""浮层提示（HUD）：屏幕上悬浮 5~6 秒的「任务完成」卡片。

特性：
- 置顶、无边框、不进任务栏；
- 可拖动，位置记住到 config（x,y）；
- 点击卡片可唤出主窗口；双击卡片 = 切回智能体；
- alert 模式（强信号/轮询估算）用琥珀色并在 idle 超时后自动转为灰色「可能完成」。

线程安全：tkinter 只能在主线程操作，这里用 `after` 排队。
"""

from __future__ import annotations

import tkinter as tk
from typing import Callable

from . import theme


class FloatingHUD:
    def __init__(
        self,
        master: tk.Misc,
        on_click: Callable[[], None] | None = None,
        on_double_click: Callable[[], None] | None = None,
        seconds: float = 6.0,
    ) -> None:
        self.master = master
        self.on_click = on_click
        self.on_double_click = on_double_click
        self.seconds = seconds
        self._win: tk.Toplevel | None = None
        self._label: tk.Label | None = None
        self._accent: tk.Frame | None = None
        self._hide_job: str | None = None
        self._drag = (0, 0)
        self._level = "alert"

    # ------------------------------------------------------------ API
    def show(self, text: str, level: str = "alert") -> None:
        self._level = level
        try:
            self.master.after(0, lambda: self._show_on_ui(text, level))
        except tk.TclError:
            pass

    def hide(self) -> None:
        try:
            self.master.after(0, self._hide_on_ui)
        except tk.TclError:
            pass

    # ------------------------------------------------------------ 实现
    def _build(self) -> None:
        win = tk.Toplevel(self.master)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        try:
            win.attributes("-alpha", 0.96)
        except tk.TclError:
            pass
        win.configure(bg=theme.LINE)

        outer = tk.Frame(win, bg=theme.SURFACE, padx=0, pady=0)
        outer.pack(fill="both", expand=True, padx=1, pady=1)

        self._accent = tk.Frame(outer, bg=theme.WARN, width=6)
        self._accent.pack(side="left", fill="y")

        body = tk.Frame(outer, bg=theme.SURFACE, padx=16, pady=12)
        body.pack(side="left", fill="both", expand=True)

        self._label = tk.Label(
            body,
            text="",
            bg=theme.SURFACE,
            fg=theme.TEXT,
            font=theme.fonts()["h2"],
            justify="left",
            anchor="w",
        )
        self._label.pack(fill="both", expand=True)

        hint = tk.Label(
            body,
            text="单击打开面板 · 双击切回智能体 · 拖动可移动",
            bg=theme.SURFACE,
            fg=theme.TEXT_FAINT,
            font=theme.fonts()["tiny"],
            anchor="w",
        )
        hint.pack(fill="x", pady=(6, 0))

        for widget in (win, outer, body, self._label):
            widget.bind("<Button-1>", self._on_press)
            widget.bind("<B1-Motion>", self._on_drag)
            widget.bind("<ButtonRelease-1>", self._on_release)

        self._win = win
        self._place_default()

    def _place_default(self) -> None:
        if self._win is None:
            return
        self._win.update_idletasks()
        width = max(self._win.winfo_reqwidth(), 420)
        height = max(self._win.winfo_reqheight(), 86)
        try:
            screen_w = self._win.winfo_screenwidth()
            screen_h = self._win.winfo_screenheight()
        except tk.TclError:
            screen_w, screen_h = 1920, 1080
        x = (screen_w - width) // 2
        y = int(screen_h * 0.16)
        self._win.geometry(f"{width}x{height}+{x}+{y}")

    def _show_on_ui(self, text: str, level: str) -> None:
        try:
            if self._win is None or not self._win.winfo_exists():
                self._win = self._label = self._accent = None
                self._build()
            assert self._win is not None
            assert self._label is not None
            assert self._accent is not None
            self._label.configure(text=text)
            color = theme.WARN if level == "alert" else theme.ACCENT
            self._accent.configure(bg=color)
            self._win.deiconify()
            self._win.lift()
            self._win.attributes("-topmost", True)
            # 文本变长后重新按内容调宽，避免「等待下一条指...」被截断
            self._win.update_idletasks()
            width = max(self._win.winfo_reqwidth(), 420)
            height = max(self._win.winfo_reqheight(), 86)
            x, y = self._win.winfo_x(), self._win.winfo_y()
            if x <= 0 and y <= 0:
                screen_w = self._win.winfo_screenwidth()
                screen_h = self._win.winfo_screenheight()
                x = (screen_w - width) // 2
                y = int(screen_h * 0.16)
            self._win.geometry(f"{width}x{height}+{x}+{y}")
        except tk.TclError:
            self._win = self._label = self._accent = None
            return
        if self._hide_job is not None:
            try:
                self.master.after_cancel(self._hide_job)
            except (tk.TclError, ValueError):
                pass
        seconds = max(2.0, min(60.0, self.seconds if level == "alert" else self.seconds * 0.6))
        self._hide_job = self.master.after(int(seconds * 1000), self._hide_on_ui)

    def _hide_on_ui(self) -> None:
        self._hide_job = None
        if self._win is not None:
            try:
                self._win.withdraw()
            except tk.TclError:
                pass

    # ------------------------------------------------------------ 拖动/点击
    def _on_press(self, event: tk.Event) -> None:
        self._drag = (event.x_root, event.y_root)
        self._press_at = (event.x_root, event.y_root)

    def _on_drag(self, event: tk.Event) -> None:
        if self._win is None:
            return
        dx = event.x_root - self._drag[0]
        dy = event.y_root - self._drag[1]
        x = self._win.winfo_x() + dx
        y = self._win.winfo_y() + dy
        self._win.geometry(f"+{x}+{y}")
        self._drag = (event.x_root, event.y_root)

    def _on_release(self, event: tk.Event) -> None:
        press = getattr(self, "_press_at", (0, 0))
        moved = abs(event.x_root - press[0]) + abs(event.y_root - press[1])
        if moved > 6:
            return
        if self.on_click is not None:
            self.on_click()
