"""界面视觉规范：深色「任务驾驶舱」风格。

设计要点（刻意的，不是默认灰）：
- 底色近黑 #0B0E14，面板 #151A23，分隔线 #222B38；
- 主色青 #38BDF8（运行中/按键），警告琥珀 #F5A524（待确认），成功绿 #34D399，错误红 #F87171；
- 字体优先「微软雅黑 UI」，标题 18/15，正文 10，数字用等宽 Consolas 突出端口/计数。
"""

from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

BG = "#0B0E14"
SURFACE = "#151A23"
SURFACE_ALT = "#1C2330"
LINE = "#263040"
TEXT = "#E6EDF6"
TEXT_DIM = "#8B9AB0"
TEXT_FAINT = "#5C6B80"
ACCENT = "#38BDF8"
ACCENT_DIM = "#1E6E96"
WARN = "#F5A524"
OK = "#34D399"
ERR = "#F87171"
CHIP = "#20293A"

FONT_FAMILY = "Microsoft YaHei UI"


def fonts() -> dict[str, tkfont.Font]:
    family = FONT_FAMILY
    available = set(tkfont.families())
    if family not in available:
        family = "Segoe UI" if "Segoe UI" in available else "TkDefaultFont"
    mono = "Consolas" if "Consolas" in available else "Courier New"
    return {
        "title": tkfont.Font(family=family, size=17, weight="bold"),
        "subtitle": tkfont.Font(family=family, size=10),
        "h2": tkfont.Font(family=family, size=12, weight="bold"),
        "body": tkfont.Font(family=family, size=10),
        "small": tkfont.Font(family=family, size=9),
        "tiny": tkfont.Font(family=family, size=8),
        "chip": tkfont.Font(family=family, size=9, weight="bold"),
        "mono": tkfont.Font(family=mono, size=10),
        "mono_small": tkfont.Font(family=mono, size=9),
        "hero": tkfont.Font(family=family, size=26, weight="bold"),
    }


def apply(root: tk.Misc) -> dict[str, tkfont.Font]:
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass
    f = fonts()
    style.configure(".", background=BG, foreground=TEXT, font=f["body"], borderwidth=0)
    style.configure("TFrame", background=BG)
    style.configure("Surface.TFrame", background=SURFACE)
    style.configure("TLabel", background=BG, foreground=TEXT)
    style.configure("Dim.TLabel", background=BG, foreground=TEXT_DIM, font=f["small"])
    style.configure("Surface.TLabel", background=SURFACE, foreground=TEXT)
    style.configure("TButton", background=SURFACE_ALT, foreground=TEXT, borderwidth=0, padding=(12, 6), font=f["body"])
    style.map(
        "TButton",
        background=[("active", LINE), ("pressed", ACCENT_DIM), ("disabled", SURFACE)],
        foreground=[("disabled", TEXT_FAINT)],
    )
    style.configure("Accent.TButton", background=ACCENT, foreground="#0B0E14", font=f["body"])
    style.map("Accent.TButton", background=[("active", "#61CEFA"), ("pressed", ACCENT_DIM)], foreground=[("active", "#0B0E14")])
    style.configure("Ghost.TButton", background=BG, foreground=TEXT_DIM, padding=(8, 4))
    style.map("Ghost.TButton", background=[("active", SURFACE)], foreground=[("active", TEXT)])
    style.configure("TCheckbutton", background=BG, foreground=TEXT, font=f["body"])
    style.map("TCheckbutton", background=[("active", BG)], foreground=[("active", TEXT)])
    style.configure("Surface.TCheckbutton", background=SURFACE, foreground=TEXT)
    style.map("Surface.TCheckbutton", background=[("active", SURFACE)])
    style.configure("TRadiobutton", background=BG, foreground=TEXT, font=f["body"])
    style.map("TRadiobutton", background=[("active", BG)])
    style.configure("TEntry", fieldbackground=SURFACE_ALT, foreground=TEXT, insertcolor=TEXT, borderwidth=0, padding=6)
    style.map("TEntry", fieldbackground=[("disabled", SURFACE)])
    style.configure("TCombobox", fieldbackground=SURFACE_ALT, background=SURFACE_ALT, foreground=TEXT, arrowcolor=TEXT, padding=4)
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", SURFACE_ALT)],
        foreground=[("readonly", TEXT)],
        selectbackground=[("readonly", SURFACE_ALT)],
        selectforeground=[("readonly", TEXT)],
    )
    style.configure("TNotebook", background=BG, borderwidth=0, tabmargins=(0, 0, 0, 0))
    style.configure("TNotebook.Tab", background=BG, foreground=TEXT_DIM, padding=(16, 8), font=f["body"])
    style.map("TNotebook.Tab", background=[("selected", SURFACE)], foreground=[("selected", ACCENT)])
    style.configure("TSeparator", background=LINE)
    for orient in ("Vertical", "Horizontal"):
        style.configure(
            f"{orient}.TScrollbar",
            background=SURFACE_ALT,
            troughcolor=BG,
            bordercolor=BG,
            darkcolor=SURFACE_ALT,
            lightcolor=SURFACE_ALT,
            arrowcolor=TEXT_DIM,
            gripcount=0,
            borderwidth=0,
            width=11,
        )
        style.map(
            f"{orient}.TScrollbar",
            background=[("active", LINE), ("pressed", ACCENT_DIM)],
            arrowcolor=[("active", TEXT)],
        )
        style.element_create(f"{orient}.aiwatch.trough", "from", "clam")
        style.layout(
            f"{orient}.TScrollbar",
            [
                (f"{orient}.Scrollbar.trough", {"sticky": "ns" if orient == "Vertical" else "ew", "children": [
                    (f"{orient}.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"}),
                ]}),
            ],
        )
    style.configure("Horizontal.TScale", background=BG, troughcolor=SURFACE_ALT)
    try:
        root.option_add("*TCombobox*Listbox.background", SURFACE_ALT)
        root.option_add("*TCombobox*Listbox.foreground", TEXT)
        root.option_add("*TCombobox*Listbox.selectBackground", ACCENT_DIM)
    except tk.TclError:
        pass
    return f


def state_color(state: str) -> str:
    return {
        "idle": TEXT_FAINT,
        "busy": ACCENT,
        "pending": WARN,
        "done": OK,
    }.get(state, TEXT_DIM)


def state_text(state: str) -> str:
    return {
        "idle": "空闲",
        "busy": "执行中",
        "pending": "待确认",
        "done": "已完成",
    }.get(state, state)
