"""设置窗口：左侧分栏 + 右侧表单，保存后热应用（不需要重启）。

设计取舍：
- 不做「每改一项立刻生效」——统一「保存并应用」，避免调窗口过程中被自己的动作打断；
- 所有字段都落在 config.json，保存前走 core.config.validate()；
- 表单行用 `_row` 统一排版，避免每个页面各写一套 grid。
"""

from __future__ import annotations

import copy
import logging
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Any, Callable

from . import theme
from .theme import ACCENT, BG, CHIP, ERR, LINE, OK, SURFACE, SURFACE_ALT, TEXT, TEXT_DIM, TEXT_FAINT, WARN
from ..core.config import AppPreset, AgentConfig, Config, save as save_config
from ..core.constants import BUILTIN_APPS

log = logging.getLogger(__name__)

SECTIONS = [
    ("apps", "娱乐 App"),
    ("agents", "智能体"),
    ("behavior", "行为"),
    ("speech", "语音"),
    ("qq", "QQ 通知"),
    ("signal", "信号与接口"),
    ("startup", "启动"),
    ("logs", "日志"),
    ("about", "关于"),
]


class SettingsWindow(tk.Toplevel):
    def __init__(self, master: Any) -> None:
        super().__init__(master)
        self.master_window = master
        self.cfg: Config = copy.deepcopy(master.config_data)
        self.f = theme.fonts()
        self.title("AIWatch 设置")
        self.configure(bg=BG)
        self.geometry("1020x680")
        self.minsize(820, 560)
        self.transient(master)
        self._pages: dict[str, tk.Frame] = {}
        self._page_builders: dict[str, Callable[[tk.Frame], None]] = {
            "apps": self._page_apps,
            "agents": self._page_agents,
            "behavior": self._page_behavior,
            "speech": self._page_speech,
            "qq": self._page_qq,
            "signal": self._page_signal,
            "startup": self._page_startup,
            "logs": self._page_logs,
            "about": self._page_about,
        }
        # 行状态先占位，避免「没打开过的页」在保存时炸 AttributeError
        self._app_rows: list[dict[str, Any]] = []
        self._agent_rows: list[dict[str, Any]] = []
        self._current = ""
        self._build()
        for key, _label in SECTIONS:
            self._ensure_page(key)
        self._show("apps")

    def _ensure_page(self, key: str) -> tk.Frame:
        if key not in self._pages:
            page = tk.Frame(self.content, bg=SURFACE)
            self._pages[key] = page
            self._page_builders[key](page)
        return self._pages[key]

    # ------------------------------------------------------------ 骨架
    def _build(self) -> None:
        header = tk.Frame(self, bg=BG)
        header.pack(fill="x", padx=20, pady=(16, 8))
        tk.Label(header, text="设置", bg=BG, fg=TEXT, font=self.f["title"]).pack(side="left")
        tk.Label(
            header,
            text="改完点「保存并应用」，立即生效",
            bg=BG,
            fg=TEXT_FAINT,
            font=self.f["small"],
        ).pack(side="left", padx=12)

        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True, padx=20)

        nav = tk.Frame(body, bg=BG, width=150)
        nav.pack(side="left", fill="y")
        nav.pack_propagate(False)
        self._nav_buttons: dict[str, tk.Button] = {}
        for key, label in SECTIONS:
            button = tk.Button(
                nav,
                text=label,
                bg=BG,
                fg=TEXT_DIM,
                activebackground=SURFACE,
                activeforeground=TEXT,
                bd=0,
                anchor="w",
                padx=12,
                pady=8,
                font=self.f["body"],
                command=lambda k=key: self._show(k),
            )
            button.pack(fill="x", pady=1)
            self._nav_buttons[key] = button

        self.content = tk.Frame(body, bg=SURFACE, highlightbackground=LINE, highlightthickness=1)
        self.content.pack(side="right", fill="both", expand=True, padx=(14, 0))

        footer = tk.Frame(self, bg=BG)
        footer.pack(fill="x", padx=20, pady=12)
        ttk.Button(footer, text="还原默认", style="Ghost.TButton", command=self._reset).pack(side="left")
        ttk.Button(footer, text="取消", style="TButton", command=self.destroy).pack(side="right")
        ttk.Button(footer, text="保存并应用", style="Accent.TButton", command=self._save).pack(side="right", padx=8)
        self._status = tk.Label(footer, text="", bg=BG, fg=TEXT_FAINT, font=self.f["tiny"])
        self._status.pack(side="left", padx=12)

    def _show(self, key: str) -> None:
        self._ensure_page(key)
        for page in self._pages.values():
            page.pack_forget()
        self._pages[key].pack(fill="both", expand=True, padx=18, pady=16)
        for name, button in self._nav_buttons.items():
            button.configure(bg=SURFACE if name == key else BG, fg=ACCENT if name == key else TEXT_DIM)
        self._current = key
        self._scroll_to_top(key)

    def _scroll_to_top(self, key: str) -> None:
        canvas = getattr(self, f"_canvas_{key}", None)
        if canvas is not None:
            canvas.yview_moveto(0)

    # ------------------------------------------------------------ 排版工具
    def _h(self, parent: tk.Misc, text: str, sub: str = "", gap: int = 2) -> None:
        tk.Label(parent, text=text, bg=SURFACE, fg=TEXT, font=self.f["h2"], anchor="w").pack(fill="x", pady=(gap, 2))
        if sub:
            tk.Label(
                parent,
                text=sub,
                bg=SURFACE,
                fg=TEXT_FAINT,
                font=self.f["small"],
                anchor="w",
                justify="left",
                wraplength=620,
            ).pack(fill="x", pady=(0, 10))

    def _row(self, parent: tk.Misc, label: str, hint: str = "") -> tk.Frame:
        row = tk.Frame(parent, bg=SURFACE)
        row.pack(fill="x", pady=4)
        tk.Label(row, text=label, bg=SURFACE, fg=TEXT_DIM, font=self.f["body"], width=16, anchor="w").pack(side="left")
        holder = tk.Frame(row, bg=SURFACE)
        holder.pack(side="left", fill="x", expand=True)
        if hint:
            tk.Label(
                holder, text=hint, bg=SURFACE, fg=TEXT_FAINT, font=self.f["tiny"], anchor="w"
            ).pack(fill="x", pady=(0, 2))
        return holder

    def _entry(self, parent: tk.Misc, value: str, width: int = 28) -> ttk.Entry:
        var = tk.StringVar(value=value)
        entry = ttk.Entry(parent, textvariable=var, width=width)
        entry.pack(side="left")
        entry.var = var  # type: ignore[attr-defined]
        return entry

    def _check(self, parent: tk.Misc, text: str, value: bool) -> tk.BooleanVar:
        var = tk.BooleanVar(value=value)
        ttk.Checkbutton(parent, text=text, variable=var, style="Surface.TCheckbutton").pack(side="left")
        return var

    def _scroll_frame(self, page: tk.Frame, key: str) -> tk.Frame:
        outer = tk.Frame(page, bg=SURFACE)
        outer.pack(fill="both", expand=True)
        canvas = tk.Canvas(outer, bg=SURFACE, highlightthickness=0)
        bar = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview, style="Vertical.TScrollbar")
        canvas.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        inner = tk.Frame(canvas, bg=SURFACE)
        window = canvas.create_window((0, 0), window=inner, anchor="nw")
        inner.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(window, width=e.width))
        setattr(self, f"_canvas_{key}", canvas)
        return inner

    # ------------------------------------------------------------ 娱乐 App
    def _page_apps(self, page: tk.Frame) -> None:
        self._h(
            page,
            "娱乐 App 黑名单",
            "勾选的程序在「AI 完成」时会被最小化/移出屏幕（绝不关闭进程，防止丢草稿）。"
            "名称只是给你看的，真正匹配用「进程名」列表。",
        )
        inner = self._scroll_frame(page, "apps")
        self._app_rows: list[dict[str, Any]] = []
        for preset in self.cfg.apps:
            row = tk.Frame(inner, bg=SURFACE_ALT)
            row.pack(fill="x", pady=3)
            var_selected = tk.BooleanVar(value=preset.selected)
            ttk.Checkbutton(row, variable=var_selected, style="Surface.TCheckbutton").pack(side="left", padx=(8, 4))
            name_var = tk.StringVar(value=preset.name)
            ttk.Entry(row, textvariable=name_var, width=12).pack(side="left", padx=2, pady=6)
            proc_var = tk.StringVar(value=", ".join(preset.process))
            ttk.Entry(row, textvariable=proc_var, width=22).pack(side="left", padx=2, pady=6)
            title_var = tk.StringVar(value=preset.title_re if preset.title_re != ".+" else "")
            ttk.Entry(row, textvariable=title_var, width=11).pack(side="left", padx=2, pady=6)
            tk.Label(row, text="标题正则", bg=SURFACE_ALT, fg=TEXT_FAINT, font=self.f["tiny"]).pack(side="left", padx=(4, 8))
            self._app_rows.append(
                {
                    "id": preset.id,
                    "selected": var_selected,
                    "name": name_var,
                    "process": proc_var,
                    "title": title_var,
                    "path_hint": preset.path_hint,
                    "launch_exe": preset.launch_exe,
                    "row": row,
                }
            )

        actions = tk.Frame(inner, bg=SURFACE)
        actions.pack(fill="x", pady=(10, 4))
        ttk.Button(actions, text="添加一行", style="TButton", command=self._add_app_row).pack(side="left")
        ttk.Button(actions, text="删除勾选行", style="Ghost.TButton", command=self._del_app_rows).pack(side="left", padx=8)
        ttk.Button(actions, text="从运行中的程序选择…", style="Accent.TButton", command=self._open_app_picker).pack(
            side="left", padx=(0, 8)
        )
        ttk.Button(actions, text="测试匹配", style="Ghost.TButton", command=self._test_app_match).pack(side="left", padx=(0, 8))
        ttk.Button(actions, text="取进程名", style="Ghost.TButton", command=self._pick_running_process).pack(side="left")
        tk.Label(
            inner,
            text="小贴士：抖音可能是「抖音.exe」或「douyin.exe」；微信是 WeChat.exe；QQ 是 QQ.exe 或 QQNT 的 QQ.exe。\n"
            "标题为正则，留空视为 .+（不限制）。",
            bg=SURFACE,
            fg=TEXT_FAINT,
            font=self.f["tiny"],
            justify="left",
            anchor="w",
        ).pack(fill="x", pady=(8, 0))

    def _toast(self, text: str) -> None:
        label = getattr(self, "_status", None)
        if label is None:
            return
        try:
            label.configure(text=text, fg=OK)
        except tk.TclError:
            pass

    def _selected_app_presets(self) -> list[AppPreset]:
        """把当前界面上的行翻译成 AppPreset（还没保存也能测）。"""
        presets: list[AppPreset] = []
        for row in self._app_rows:
            processes = [item.strip() for item in str(row["process"].get()).split(",") if item.strip()]
            title = str(row["title"].get()).strip() or ".+"
            presets.append(
                AppPreset(
                    id=str(row.get("id") or ""),
                    name=str(row["name"].get()).strip() or "未命名",
                    selected=bool(row["selected"].get()),
                    process=processes,
                    title_re=title,
                )
            )
        return presets

    def _open_app_picker(self) -> None:
        from .app_picker import AppPickerDialog, collect_candidates

        candidates = collect_candidates(self.cfg.agents)
        if not candidates:
            messagebox.showinfo(
                "没找到可选的程序",
                "现在没有可见的窗口。先把想监控的娱乐 App（抖音/微信/浏览器）打开，再回来点这个按钮。",
                parent=self,
            )
            return
        dialog = AppPickerDialog(self, candidates, font=self.f)
        self.wait_window(dialog)
        chosen = dialog.result or []
        if not chosen:
            return
        known = {name.lower() for preset in self.cfg.apps for name in preset.process}
        added = []
        for preset in chosen:
            if preset.process and preset.process[0].lower() in known:
                continue
            self.cfg.apps.append(preset)
            known.add(preset.process[0].lower())
            added.append(preset)
        self._pages.pop("apps").destroy()
        self._show("apps")
        if added:
            self._toast("已加入：" + "、".join(item.name for item in added))
        else:
            messagebox.showinfo("已经有了", "选中的程序已经在列表里了。", parent=self)

    def _test_app_match(self) -> None:
        from .app_picker import check_presets

        presets = [item for item in self._selected_app_presets() if item.selected]
        if not presets:
            messagebox.showinfo("没有勾选", "先勾上要监控的娱乐 App，再点「测试匹配」。", parent=self)
            return
        outcome = check_presets(presets)
        hits = outcome["hits"]
        unmatched = outcome["unmatched"]
        lines: list[str] = []
        if hits:
            lines.append("会收起：")
            lines.extend(f"  ✓ {name} — {window.exe_name} — {window.title[:40]}" for name, window in hits[:12])
        if unmatched:
            lines.append("")
            lines.append("没命中（这些 App 现在没窗口，或者进程名不对）：")
            lines.extend(f"  ✗ {preset.name}（进程名：{', '.join(preset.process) or '空'}）" for preset in unmatched)
        if not hits and not unmatched:
            lines.append("没有任何可见窗口。")
        sample = "\n".join(f"  · {w.exe_name} — {w.title[:40]}" for w in outcome["sampled"][:12])
        if unmatched:
            lines.append("")
            lines.append("当前可见窗口（拿去对照进程名）：")
            lines.append(sample or "  （空）")
            messagebox.showwarning("有没命中的", "\n".join(lines), parent=self)
        else:
            messagebox.showinfo("全部命中", "\n".join(lines), parent=self)

    def _add_app_row(self) -> None:
        import uuid

        preset = AppPreset(id=f"app-{uuid.uuid4().hex[:8]}", name="新应用", selected=True, process=[])
        self.cfg.apps.append(preset)
        self._pages.pop("apps").destroy()
        self._show("apps")

    def _del_app_rows(self) -> None:
        keep = []
        for cfg_app, row in zip(list(self.cfg.apps), self._app_rows):
            if row["selected"].get():
                continue
            keep.append(cfg_app)
        self.cfg.apps = keep
        self._pages.pop("apps").destroy()
        self._show("apps")

    def _pick_running_process(self) -> None:
        from ..services.windows import enumerate_windows

        names = sorted({w.exe_name for w in enumerate_windows() if w.exe_name})
        if not names:
            messagebox.showinfo("没有可用窗口", "当前没有可枚举的窗口")
            return
        chooser = tk.Toplevel(self)
        chooser.title("选择进程")
        chooser.configure(bg=BG)
        chooser.geometry("360x420")
        tk.Label(chooser, text="点一个进程名加入第一个输入框", bg=BG, fg=TEXT_DIM, font=self.f["small"]).pack(pady=8)
        box = tk.Listbox(chooser, bg=SURFACE_ALT, fg=TEXT, selectbackground=ACCENT, bd=0, highlightthickness=0)
        box.pack(fill="both", expand=True, padx=12, pady=(0, 8))
        for name in names:
            box.insert("end", name)

        def apply_choice() -> None:
            selection = box.curselection()
            if selection:
                name = names[selection[0]]
                self.clipboard_clear()
                self.clipboard_append(name)
                messagebox.showinfo("已复制", f"{name} 已复制到剪贴板，粘贴到进程名列即可")
            chooser.destroy()

        ttk.Button(chooser, text="选用并复制", style="Accent.TButton", command=apply_choice).pack(pady=(0, 12))

    # ------------------------------------------------------------ 智能体
    def _page_agents(self, page: tk.Frame) -> None:
        self._h(
            page,
            "智能体窗口识别",
            "AI 完成任务后，AIWatch 要把对应智能体的窗口弹到最前并分屏。"
            "「进程名」必填，「标题正则」可选（同一进程有多个窗口时用来挑主窗口）。",
        )
        inner = self._scroll_frame(page, "agents")
        self._agent_rows: list[dict[str, Any]] = []
        for agent in self.cfg.agents:
            row = tk.Frame(inner, bg=SURFACE_ALT)
            row.pack(fill="x", pady=3)
            id_var = tk.StringVar(value=agent.id)
            ttk.Entry(row, textvariable=id_var, width=12).pack(side="left", padx=6, pady=6)
            name_var = tk.StringVar(value=agent.name)
            ttk.Entry(row, textvariable=name_var, width=12).pack(side="left", padx=2, pady=6)
            proc_var = tk.StringVar(value=", ".join(agent.process))
            ttk.Entry(row, textvariable=proc_var, width=22).pack(side="left", padx=2, pady=6)
            title_var = tk.StringVar(value=agent.title_re if agent.title_re != ".+" else "")
            ttk.Entry(row, textvariable=title_var, width=18).pack(side="left", padx=2, pady=6)
            enabled_var = tk.BooleanVar(value=agent.enabled)
            ttk.Checkbutton(row, text="启用", variable=enabled_var, style="Surface.TCheckbutton").pack(side="left", padx=6)
            self._agent_rows.append(
                {
                    "id": id_var,
                    "name": name_var,
                    "process": proc_var,
                    "title": title_var,
                    "enabled": enabled_var,
                    "exe": agent.exe,
                    "adapter": agent.adapter,
                }
            )
        actions = tk.Frame(inner, bg=SURFACE)
        actions.pack(fill="x", pady=(10, 0))
        ttk.Button(actions, text="添加智能体", style="TButton", command=self._add_agent_row).pack(side="left")
        ttk.Button(actions, text="删除最后一行", style="Ghost.TButton", command=self._del_agent_row).pack(side="left", padx=8)
        tk.Label(
            inner,
            text="事件上报时的 agent_id 必须和这里的 id 一致；进程名不区分大小写。\n"
            "窗口最小化也能被找回；仍找不到就运行 AIWatch.exe --probe-agents，把输出发给开发者即可定位。",
            bg=SURFACE,
            fg=TEXT_FAINT,
            font=self.f["tiny"],
            justify="left",
            anchor="w",
        ).pack(fill="x", pady=(8, 0))

    def _add_agent_row(self) -> None:
        self.cfg.agents.append(AgentConfig(id=f"agent{len(self.cfg.agents) + 1}", name="新智能体", exe="", process=[], title_re=".+"))
        self._pages.pop("agents").destroy()
        self._show("agents")

    def _del_agent_row(self) -> None:
        if self.cfg.agents:
            self.cfg.agents.pop()
        self._pages.pop("agents").destroy()
        self._show("agents")

    # ------------------------------------------------------------ 行为
    def _page_behavior(self, page: tk.Frame) -> None:
        inner = self._scroll_frame(page, "behavior")
        self._h(inner, "完成时的动作", "默认按你描述的场景：收起娱乐 App → 分屏智能体 → 弹到最前 → 语音/QQ 通知。")
        b = self.cfg.behavior
        self._v_minimize = self._check(self._row(inner, "收起娱乐 App"), "启用", b.minimize_on_complete)
        self._v_restore = self._check(self._row(inner, "记录现场供之后还原"), "启用（只记 hwnd/位置，不碰内容）", b.restore_previous)
        self._v_focus = self._check(self._row(inner, "把智能体弹到最前"), "启用", b.focus_on_complete)
        self._v_auto_confirm = self._check(self._row(inner, "弱信号直接当完成"), "关掉=弱信号先问你（推荐）", b.auto_confirm_weak)

        row = self._row(inner, "最多分屏栏数", "超过就回到「只弹一个」策略")
        self._v_max_split = tk.IntVar(value=b.max_split)
        ttk.Spinbox(row, from_=1, to=4, textvariable=self._v_max_split, width=6).pack(side="left")
        tk.Label(row, text="栏", bg=SURFACE, fg=TEXT_FAINT, font=self.f["small"]).pack(side="left", padx=4)

        row = self._row(inner, "每栏最小宽度", "窗口太窄会读不清，默认 420px")
        self._v_min_width = tk.IntVar(value=b.min_column_width)
        ttk.Spinbox(row, from_=280, to=800, increment=20, textvariable=self._v_min_width, width=8).pack(side="left")
        tk.Label(row, text="px", bg=SURFACE, fg=TEXT_FAINT, font=self.f["small"]).pack(side="left", padx=4)

        row = self._row(inner, "抢前台防抖", "两秒内多个智能体完成时，只抢一次前台")
        self._v_debounce = tk.DoubleVar(value=b.focus_debounce_s)
        ttk.Spinbox(row, from_=0.0, to=60.0, increment=0.5, textvariable=self._v_debounce, width=8).pack(side="left")
        tk.Label(row, text="秒", bg=SURFACE, fg=TEXT_FAINT, font=self.f["small"]).pack(side="left", padx=4)

        row = self._row(inner, "浮层停留", "屏幕顶部提示卡显示多久")
        self._v_hud = tk.DoubleVar(value=b.hud_seconds)
        ttk.Spinbox(row, from_=2.0, to=60.0, increment=1.0, textvariable=self._v_hud, width=8).pack(side="left")
        tk.Label(row, text="秒", bg=SURFACE, fg=TEXT_FAINT, font=self.f["small"]).pack(side="left", padx=4)

        row = self._row(inner, "回到工作台热键", "按一下就回到工作台")
        self._v_hotkey = tk.StringVar(value=b.hotkey_accept)
        ttk.Entry(row, textvariable=self._v_hotkey, width=18).pack(side="left")
        tk.Label(row, text="格式：Ctrl+Alt+F9", bg=SURFACE, fg=TEXT_FAINT, font=self.f["small"]).pack(side="left", padx=6)

        row = self._row(inner, "手动完成热键", "没接钩子的智能体（Trae、ChatGPT 网页）：按一下就把当前窗口标记为完成")
        self._v_hotkey_done = tk.StringVar(value=b.hotkey_done)
        ttk.Entry(row, textvariable=self._v_hotkey_done, width=18).pack(side="left")
        tk.Label(row, text="格式：Ctrl+Alt+F10", bg=SURFACE, fg=TEXT_FAINT, font=self.f["small"]).pack(side="left", padx=6)

    # ------------------------------------------------------------ 语音
    def _page_speech(self, page: tk.Frame) -> None:
        inner = self._scroll_frame(page, "speech")
        self._h(inner, "语音播报", "走 Windows SAPI：蓝牙音箱先在系统里连好并设为默认播放设备，这里选音色即可。")
        s = self.cfg.speech
        self._v_speech_enabled = self._check(self._row(inner, "完成时播报"), "启用", s.enabled)
        self._v_speak_pending = self._check(self._row(inner, "待确认也提醒"), "弱信号需要你确认时也念一句", s.speak_on_pending)

        row = self._row(inner, "音色")
        voices: list[str] = []
        try:
            from ..services.speech import SpeechService

            voices = SpeechService.list_voices()
        except Exception:  # noqa: BLE001
            voices = []
        self._v_voice = tk.StringVar(value=s.voice or (voices[0] if voices else ""))
        combo = ttk.Combobox(row, textvariable=self._v_voice, values=voices, width=34, state="readonly" if voices else "normal")
        combo.pack(side="left")

        row = self._row(inner, "语速")
        self._v_rate = tk.IntVar(value=s.rate)
        tk.Scale(row, from_=-6, to=8, orient="horizontal", variable=self._v_rate, length=240, bg=SURFACE, fg=TEXT_DIM,
                 highlightthickness=0, troughcolor=SURFACE_ALT, sliderrelief="flat", showvalue=True).pack(side="left")

        row = self._row(inner, "音量")
        self._v_volume = tk.IntVar(value=s.volume)
        tk.Scale(row, from_=0, to=100, orient="horizontal", variable=self._v_volume, length=240, bg=SURFACE, fg=TEXT_DIM,
                 highlightthickness=0, troughcolor=SURFACE_ALT, sliderrelief="flat", showvalue=True).pack(side="left")

        row = self._row(inner, "播报文案")
        self._v_speech_single = tk.StringVar(value=s.speech_text or "任务完成了，回来看看。")
        ttk.Entry(row, textvariable=self._v_speech_single, width=50).pack(side="left")

        row = self._row(inner, "多任务文案")
        self._v_speech_multi = tk.StringVar(value=s.speech_text_multi or "有 {count} 个任务完成了，回来看看。")
        ttk.Entry(row, textvariable=self._v_speech_multi, width=50).pack(side="left")

        actions = tk.Frame(inner, bg=SURFACE)
        actions.pack(fill="x", pady=12)
        ttk.Button(actions, text="试听", style="Accent.TButton", command=self._try_speak).pack(side="left")

    def _try_speak(self) -> None:
        try:
            from ..services.speech import SpeechService

            service = SpeechService(self.cfg)
            service.speak(self._v_speech_single.get() or "任务完成了，回来看看。")
            self._status.configure(text="已发送试听", fg=OK)
        except Exception as exc:  # noqa: BLE001
            self._status.configure(text=f"试听失败: {exc}", fg=ERR)

    # ------------------------------------------------------------ QQ
    def _page_qq(self, page: tk.Frame) -> None:
        inner = self._scroll_frame(page, "qq")
        self._h(inner, "QQ 通知（人离开电脑时用）", "两条通道：OneBot（推荐，本机 SnowLuma / NapCat 已在跑就用这个）；官方机器人（要 appid/secret，走开放平台）。")
        q = self.cfg.qq
        self._v_qq_enabled = self._check(self._row(inner, "总开关"), "完成时发 QQ 消息", q.enabled)

        tk.Label(inner, text="通道 A · OneBot / SnowLuma", bg=SURFACE, fg=ACCENT, font=self.f["h2"]).pack(anchor="w", pady=(12, 4))
        self._v_onebot_enabled = self._check(self._row(inner, "启用"), "本机 OneBot HTTP 服务", q.onebot.enabled)
        row = self._row(inner, "接口地址", "形如 http://127.0.0.1:3000")
        self._v_onebot_url = tk.StringVar(value=q.onebot.base_url)
        ttk.Entry(row, textvariable=self._v_onebot_url, width=34).pack(side="left")
        ttk.Button(row, text="自动探测 SnowLuma", style="Ghost.TButton", command=self._detect_snowluma).pack(side="left", padx=8)
        row = self._row(inner, "access token", "OneBot 服务端配置里的 token")
        self._v_onebot_token = tk.StringVar(value=q.onebot.access_token)
        ttk.Entry(row, textvariable=self._v_onebot_token, width=34, show="*").pack(side="left")
        row = self._row(inner, "目标 QQ 号")
        self._v_onebot_target = tk.StringVar(value=q.onebot.target_qq)
        ttk.Entry(row, textvariable=self._v_onebot_target, width=18).pack(side="left")
        row = self._row(inner, "发送方式")
        self._v_onebot_type = tk.StringVar(value=q.onebot.target_type)
        ttk.Radiobutton(row, text="私聊", variable=self._v_onebot_type, value="private").pack(side="left")
        ttk.Radiobutton(row, text="群聊（填群号）", variable=self._v_onebot_type, value="group").pack(side="left", padx=10)

        tk.Label(inner, text="通道 B · 官方 QQ 机器人", bg=SURFACE, fg=ACCENT, font=self.f["h2"]).pack(anchor="w", pady=(14, 4))
        self._v_official_enabled = self._check(self._row(inner, "启用"), "需要 q.qq.com 的 appid/secret", q.official.enabled)
        row = self._row(inner, "AppID")
        self._v_official_appid = tk.StringVar(value=q.official.app_id)
        ttk.Entry(row, textvariable=self._v_official_appid, width=30).pack(side="left")
        row = self._row(inner, "AppSecret")
        self._v_official_secret = tk.StringVar(value=q.official.app_secret)
        ttk.Entry(row, textvariable=self._v_official_secret, width=30, show="*").pack(side="left")
        row = self._row(inner, "目标")
        self._v_official_type = tk.StringVar(value=q.official.target_type)
        ttk.Radiobutton(row, text="群", variable=self._v_official_type, value="group").pack(side="left")
        ttk.Radiobutton(row, text="私聊", variable=self._v_official_type, value="c2c").pack(side="left", padx=10)
        self._v_official_target = tk.StringVar(value=q.official.target_id)
        ttk.Entry(row, textvariable=self._v_official_target, width=20).pack(side="left", padx=8)

        row = self._row(inner, "去重窗口", "短时间内多个任务只发一条")
        self._v_qq_dedupe = tk.DoubleVar(value=q.dedupe_window_s)
        ttk.Spinbox(row, from_=0.0, to=600.0, increment=10.0, textvariable=self._v_qq_dedupe, width=8).pack(side="left")
        tk.Label(row, text="秒", bg=SURFACE, fg=TEXT_FAINT, font=self.f["small"]).pack(side="left", padx=4)

        actions = tk.Frame(inner, bg=SURFACE)
        actions.pack(fill="x", pady=14)
        ttk.Button(actions, text="发一条测试消息", style="Accent.TButton", command=self._test_qq).pack(side="left")
        tk.Label(inner, text="注意：QQ 官方机器人默认只能被动回复，主动推送需要平台侧权限；OneBot 通道无此限制。",
                 bg=SURFACE, fg=TEXT_FAINT, font=self.f["tiny"], anchor="w").pack(fill="x")

    def _detect_snowluma(self) -> None:
        from ..services.qq import detect_snowluma

        info = detect_snowluma()
        if not info:
            self._status.configure(text="没找到 SnowLuma 配置，手动填吧", fg=WARN)
            return
        self._v_onebot_url.set(info["base_url"])
        if info.get("access_token"):
            self._v_onebot_token.set(info["access_token"])
        if info.get("bot_qq"):
            self._v_qq_bot_qq = info["bot_qq"]
        if not self._v_onebot_target.get():
            self._v_onebot_target.set("")
        self._status.configure(text=f"已读取 SnowLuma（端口 {info.get('port', '?')}）", fg=OK)

    def _test_qq(self) -> None:
        try:
            from ..services.qq import QQNotifier

            self._collect_qq()
            notifier = QQNotifier(self.cfg)
            result = notifier.send_now("AIWatch 测试消息：如果你收到这条，说明 QQ 通道打通了。")
            if result:
                self._status.configure(text="已发送", fg=OK)
            else:
                self._status.configure(text="发送失败，看日志（snowluma 是否在跑）", fg=ERR)
        except Exception as exc:  # noqa: BLE001
            self._status.configure(text=f"发送异常: {exc}", fg=ERR)

    # ------------------------------------------------------------ 信号
    def _page_signal(self, page: tk.Frame) -> None:
        inner = self._scroll_frame(page, "signal")
        self._h(inner, "信号接口", "智能体侧通过 HTTP 上报；轮询/UIA 是「零改动」兜底估算，准确度低于显式事件。")
        s = self.cfg.signal
        self._v_http_enabled = self._check(self._row(inner, "HTTP 事件接口"), "POST /event", s.http_enabled)
        row = self._row(inner, "监听端口")
        self._v_port = tk.IntVar(value=s.port)
        ttk.Spinbox(row, from_=1024, to=65535, increment=1, textvariable=self._v_port, width=10).pack(side="left")
        tk.Label(row, text="仅绑定 127.0.0.1", bg=SURFACE, fg=TEXT_FAINT, font=self.f["small"]).pack(side="left", padx=6)
        row = self._row(inner, "访问 Token")
        self._v_token = tk.StringVar(value=s.token)
        ttk.Entry(row, textvariable=self._v_token, width=38).pack(side="left")
        ttk.Button(row, text="重新生成", style="Ghost.TButton", command=self._regen_token).pack(side="left", padx=6)
        ttk.Button(row, text="复制", style="Ghost.TButton", command=self._copy_token).pack(side="left")

        self._v_poll_enabled = self._check(self._row(inner, "轮询估算（零改动）"), "靠窗口标题动画推断是否还在干活", s.poll_enabled)
        row = self._row(inner, "轮询间隔")
        self._v_poll_interval = tk.DoubleVar(value=s.poll_interval_s)
        ttk.Spinbox(row, from_=1.0, to=30.0, increment=0.5, textvariable=self._v_poll_interval, width=8).pack(side="left")
        tk.Label(row, text="秒", bg=SURFACE, fg=TEXT_FAINT, font=self.f["small"]).pack(side="left", padx=4)

        self._v_uia_enabled = self._check(self._row(inner, "UI 自动化探测（实验性）"), "读取窗口控件判断按钮状态，可能误判", s.uia_enabled)
        self._v_weak_confirm = self._check(
            self._row(inner, "弱信号需要确认"),
            "轮询/UIA 判定完成时先问你，而不是直接抢屏",
            s.weak_requires_confirm,
        )

        tk.Label(inner, text="接法示例（PowerShell，一行）", bg=SURFACE, fg=ACCENT, font=self.f["h2"]).pack(anchor="w", pady=(14, 4))
        sample = (
            f'Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:{s.port}/event" '
            f'-Headers @{{Authorization="Bearer {s.token}"}} -ContentType "application/json" '
            f'-Body \'{{"source":"hook","agent_id":"trae","kind":"done","session_id":"s1","summary":"改完了"}}\''
        )
        text = tk.Text(inner, height=3, bg=SURFACE_ALT, fg=TEXT_DIM, font=self.f["mono_small"], bd=0, padx=10, pady=8, wrap="word")
        text.insert("1.0", sample)
        text.configure(state="disabled")
        text.pack(fill="x")

    def _regen_token(self) -> None:
        import secrets

        self._v_token.set(secrets.token_urlsafe(24))

    def _copy_token(self) -> None:
        self.clipboard_clear()
        self.clipboard_append(self._v_token.get())
        self._status.configure(text="Token 已复制", fg=OK)

    # ------------------------------------------------------------ 启动
    def _page_startup(self, page: tk.Frame) -> None:
        inner = self._scroll_frame(page, "startup")
        self._h(inner, "启动", "后台常驻靠托盘；开机自启写 HKCU Run（不需要管理员）。")
        st = self.cfg.startup
        self._v_autorun = self._check(self._row(inner, "开机自启"), "登录后自动运行", st.autorun)
        self._v_minimized = self._check(self._row(inner, "启动后缩到托盘"), "开机时不打扰", st.start_minimized)
        tk.Label(
            inner,
            text="提示：如果你习惯用「任务计划程序」做更细的控制，也可以不勾这里，自己建一条。",
            bg=SURFACE,
            fg=TEXT_FAINT,
            font=self.f["tiny"],
            anchor="w",
            justify="left",
            wraplength=560,
        ).pack(fill="x", pady=(10, 0))

        self._h(
            inner,
            "ZCode 完成钩子",
            "在 ZCode 里挂一个 Stop 钩子：它每完成一轮就通知 AIWatch。会改 "
            "~/.zcode/cli/config.json（自动备份），改完重启 ZCode 生效。",
        )
        self._hook_status = tk.Label(
            inner,
            text="",
            bg=SURFACE,
            fg=TEXT_DIM,
            font=self.f["small"],
            anchor="w",
            justify="left",
            wraplength=640,
        )
        self._hook_status.pack(fill="x", pady=(0, 6))
        row = tk.Frame(inner, bg=SURFACE)
        row.pack(fill="x")
        ttk.Button(row, text="注册钩子", style="Accent.TButton", command=self._install_zcode_hook).pack(side="left")
        ttk.Button(row, text="卸载钩子", command=self._uninstall_zcode_hook).pack(side="left", padx=8)
        ttk.Button(row, text="复制钩子 JSON", style="Ghost.TButton", command=self._copy_hook_json).pack(
            side="left", padx=8
        )
        self._refresh_hook_status()

    # ------------------------------------------------------------ ZCode 钩子
    def _refresh_hook_status(self) -> None:
        label = getattr(self, "_hook_status", None)
        if label is None:
            return
        from ..services import zcode_hook

        try:
            ok, msg = zcode_hook.status()
        except Exception as exc:  # noqa: BLE001
            ok, msg = False, f"检测失败：{exc}"
        label.config(text=("● " if ok else "○ ") + msg, fg=OK if ok else TEXT_DIM)

    def _install_zcode_hook(self) -> None:
        from ..services import zcode_hook

        try:
            ok, msg = zcode_hook.install()
        except Exception as exc:  # noqa: BLE001
            ok, msg = False, f"注册失败：{exc}"
        log.warning("注册 ZCode 钩子: %s", msg)
        (messagebox.showinfo if ok else messagebox.showerror)("ZCode 完成钩子", msg)
        self._refresh_hook_status()

    def _copy_hook_json(self) -> None:
        from ..services import zcode_hook

        try:
            snippet = zcode_hook.hook_json()
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("钩子 JSON", f"生成失败：{exc}", parent=self)
            return
        self.clipboard_clear()
        self.clipboard_append(snippet)
        target = zcode_hook.zcode_config_path()
        messagebox.showinfo(
            "钩子 JSON 已复制",
            "已把钩子片段复制到剪贴板。\n\n"
            f"打开：{target}\n"
            "把 hooks 里的内容合并进去（或直接替换 hooks 字段），保存后重启 ZCode。",
            parent=self,
        )

    def _uninstall_zcode_hook(self) -> None:
        from ..services import zcode_hook

        if not messagebox.askyesno("ZCode 完成钩子", "确定要卸载吗？卸载后 ZCode 完成任务就不会再通知 AIWatch。"):
            return
        try:
            ok, msg = zcode_hook.uninstall()
        except Exception as exc:  # noqa: BLE001
            ok, msg = False, f"卸载失败：{exc}"
        log.warning("卸载 ZCode 钩子: %s", msg)
        (messagebox.showinfo if ok else messagebox.showerror)("ZCode 完成钩子", msg)
        self._refresh_hook_status()

    # ------------------------------------------------------------ 保存
    def _collect_qq(self) -> None:
        q = self.cfg.qq
        q.enabled = bool(self._v_qq_enabled.get())
        q.dedupe_window_s = float(self._v_qq_dedupe.get() or 0)
        q.onebot.enabled = bool(self._v_onebot_enabled.get())
        q.onebot.base_url = self._v_onebot_url.get().strip()
        q.onebot.access_token = self._v_onebot_token.get().strip()
        q.onebot.target_qq = self._v_onebot_target.get().strip()
        q.onebot.target_type = self._v_onebot_type.get()
        q.official.enabled = bool(self._v_official_enabled.get())
        q.official.app_id = self._v_official_appid.get().strip()
        q.official.app_secret = self._v_official_secret.get().strip()
        q.official.target_type = self._v_official_type.get()
        q.official.target_id = self._v_official_target.get().strip()

    def _collect(self) -> list[str]:
        errors: list[str] = []
        # apps
        apps: list[AppPreset] = []
        for row in self._app_rows:
            name = row["name"].get().strip()
            processes = [item.strip() for item in row["process"].get().split(",") if item.strip()]
            title = row["title"].get().strip() or ".+"
            apps.append(
                AppPreset(
                    id=row["id"] or name,
                    name=name or (processes[0] if processes else "未命名"),
                    selected=bool(row["selected"].get()),
                    process=processes,
                    class_re=".+",
                    title_re=title,
                    path_hint=row.get("path_hint", ""),
                    launch_exe=row.get("launch_exe"),
                )
            )
            if row["selected"].get() and not processes:
                errors.append(f"娱乐 App「{name}」勾选了但没填进程名")
        self.cfg.apps = apps
        # agents
        agents: list[AgentConfig] = []
        for row in self._agent_rows:
            processes = [item.strip() for item in row["process"].get().split(",") if item.strip()]
            agents.append(
                AgentConfig(
                    id=row["id"].get().strip() or "agent",
                    name=row["name"].get().strip() or row["id"].get().strip(),
                    exe=row.get("exe", ""),
                    process=processes,
                    title_re=row["title"].get().strip() or ".+",
                    adapter=row.get("adapter", "external"),
                    enabled=bool(row["enabled"].get()),
                )
            )
            if not processes:
                errors.append(f"智能体「{row['name'].get()}」没填进程名")
        if len({a.id for a in agents}) != len(agents):
            errors.append("智能体 id 重复")
        self.cfg.agents = agents
        # behavior
        b = self.cfg.behavior
        b.minimize_on_complete = bool(self._v_minimize.get())
        b.restore_previous = bool(self._v_restore.get())
        b.focus_on_complete = bool(self._v_focus.get())
        b.auto_confirm_weak = bool(self._v_auto_confirm.get())
        b.max_split = max(1, min(4, int(self._v_max_split.get())))
        b.min_column_width = max(280, int(self._v_min_width.get()))
        b.focus_debounce_s = max(0.0, float(self._v_debounce.get()))
        b.hud_seconds = max(2.0, float(self._v_hud.get()))
        hotkey = self._v_hotkey.get().strip() or "Ctrl+Alt+F9"
        from .hotkey import parse_hotkey

        if parse_hotkey(hotkey) is None:
            errors.append(f"热键格式不对: {hotkey}")
        b.hotkey_accept = hotkey
        hotkey_done = self._v_hotkey_done.get().strip() or "Ctrl+Alt+F10"
        if parse_hotkey(hotkey_done) is None:
            errors.append(f"手动完成热键格式不对: {hotkey_done}")
        if hotkey_done == hotkey:
            errors.append("两个热键不能相同")
        b.hotkey_done = hotkey_done
        # speech
        s = self.cfg.speech
        s.enabled = bool(self._v_speech_enabled.get())
        s.speak_on_pending = bool(self._v_speak_pending.get())
        s.voice = self._v_voice.get().strip() or s.voice
        s.rate = int(self._v_rate.get())
        s.volume = int(self._v_volume.get())
        s.speech_text = self._v_speech_single.get().strip()
        s.speech_text_multi = self._v_speech_multi.get().strip()
        # qq
        self._collect_qq()
        if self.cfg.qq.enabled and self.cfg.qq.onebot.enabled and not self.cfg.qq.onebot.target_qq:
            errors.append("QQ 已启用但没填目标 QQ 号")
        # signal
        sig = self.cfg.signal
        sig.http_enabled = bool(self._v_http_enabled.get())
        sig.port = max(1024, min(65535, int(self._v_port.get())))
        sig.token = self._v_token.get().strip() or sig.token
        sig.poll_enabled = bool(self._v_poll_enabled.get())
        sig.poll_interval_s = max(1.0, float(self._v_poll_interval.get()))
        sig.uia_enabled = bool(self._v_uia_enabled.get())
        sig.weak_requires_confirm = bool(self._v_weak_confirm.get())
        # startup
        st = self.cfg.startup
        st.autorun = bool(self._v_autorun.get())
        st.start_minimized = bool(self._v_minimized.get())
        return errors

    def _save(self) -> None:
        try:
            errors = self._collect()
            if errors:
                messagebox.showerror("还有问题", "\n".join(errors), parent=self)
                return
            problems = self.cfg.validate()
            if problems:
                messagebox.showerror("配置不合法", "\n".join(problems[:10]), parent=self)
                return
            save_config(self.cfg, self.master_window.paths.root)
            apply = getattr(self.master_window, "apply_config", None)
            if callable(apply):
                apply(self.cfg)
            # 开机自启
            from ..services import autostart

            ok, message = autostart.apply(self.cfg.startup.autorun)
            self._status.configure(text=message, fg=OK if ok else WARN)
            self.destroy()
        except Exception as exc:  # noqa: BLE001
            log.exception("保存配置失败")
            messagebox.showerror("保存失败", str(exc), parent=self)

    # ------------------------------------------------------------ 日志
    def _page_logs(self, page: tk.Frame) -> None:
        inner = self._scroll_frame(page, "logs")
        self._h(inner, "运行日志", "最近 200 行，来自数据目录的 logs\\aiwatch.log。")
        self._log_text = tk.Text(
            inner,
            height=22,
            bg=SURFACE_ALT,
            fg=TEXT_DIM,
            insertbackground=TEXT,
            bd=0,
            highlightthickness=0,
            font=self.f["mono_small"],
            wrap="none",
        )
        self._log_text.pack(fill="both", expand=True, pady=(0, 10))
        bar = ttk.Scrollbar(inner, orient="vertical", command=self._log_text.yview, style="Vertical.TScrollbar")
        bar.place(relx=1.0, rely=0.0, relheight=0.9, anchor="ne")

        buttons = tk.Frame(inner, bg=SURFACE)
        buttons.pack(fill="x")
        ttk.Button(buttons, text="刷新", style="TButton", command=self._refresh_logs).pack(side="left")
        ttk.Button(buttons, text="打开日志目录", style="Ghost.TButton", command=self._open_logs_dir).pack(side="left", padx=8)
        ttk.Button(buttons, text="打开数据目录", style="Ghost.TButton", command=self._open_data_dir).pack(side="left")

        self._h(
            inner,
            "事件历史",
            "每一轮完成/确认都会写一行到 aiwatch.db；日志文件只放运行期输出，不含聊天内容。",
        )
        self._refresh_logs()

    def _log_file(self) -> "Path":
        return self.master_window.paths.logs / "aiwatch.log"

    def _refresh_logs(self) -> None:
        try:
            path = self._log_file()
            lines: list[str] = []
            if path.exists():
                with path.open("r", encoding="utf-8", errors="replace") as handle:
                    lines = handle.readlines()[-200:]
            self._log_text.configure(state="normal")
            self._log_text.delete("1.0", "end")
            self._log_text.insert("end", "".join(lines) or "（还没有日志，跑一轮任务就会出现）")
            self._log_text.configure(state="disabled")
            self._log_text.see("end")
        except (OSError, tk.TclError) as exc:
            try:
                self._log_text.configure(state="normal")
                self._log_text.insert("end", f"\n读取日志失败: {exc}")
                self._log_text.configure(state="disabled")
            except tk.TclError:
                pass

    def _open_logs_dir(self) -> None:
        import os

        try:
            os.startfile(str(self.master_window.paths.logs))  # noqa: S606 - Windows 打开目录
        except OSError as exc:
            messagebox.showerror("打不开", str(exc), parent=self)

    def _open_data_dir(self) -> None:
        import os

        try:
            os.startfile(str(self.master_window.paths.root))  # noqa: S606 - Windows 打开目录
        except OSError as exc:
            messagebox.showerror("打不开", str(exc), parent=self)

    # ------------------------------------------------------------ 关于
    def _page_about(self, page: tk.Frame) -> None:
        from ..core.constants import VERSION

        inner = self._scroll_frame(page, "about")
        self._h(inner, f"AIWatch {VERSION}", "后台常驻，只做三件事：拦完成、收娱乐 App、叫你回来。")

        self._kv(inner, "数据目录", str(self.master_window.paths.root))
        self._kv(inner, "配置文件", str(self.master_window.paths.root / "config.json"))
        self._kv(inner, "监听端口", str(self.master_window.config_data.signal.port))
        self._kv(inner, "QQ 凭据", "已配置" if self.master_window.config_data.qq.official.app_secret else "未配置（AppSecret 用 DPAPI 加密）")

        buttons = tk.Frame(inner, bg=SURFACE)
        buttons.pack(fill="x", pady=(14, 0))
        ttk.Button(buttons, text="导出配置", style="TButton", command=self._export_config).pack(side="left")
        ttk.Button(buttons, text="导入配置", style="Ghost.TButton", command=self._import_config).pack(side="left", padx=8)
        ttk.Button(buttons, text="恢复出厂", style="Ghost.TButton", command=self._reset).pack(side="left")

        self._h(
            inner,
            "需要你亲手做一次的几件事",
            "1) 语音：装好中文语音包（Windows 设置 → 时间和语言 → 语音），在「语音」页点试听；\n"
            "2) QQ：到 q.qq.com 建机器人，把 AppID/AppSecret 填到「QQ 通知」，先用「测试通道」验一次；\n"
            "3) ZCode：在「启动」页点「注册钩子」，然后重启 ZCode；\n"
            "4) 娱乐 App：确认进程名对得上（任务管理器 → 详细信息 → 名称）。",
            gap=18,
        )

    def _kv(self, parent: tk.Frame, key: str, value: str) -> None:
        row = tk.Frame(parent, bg=SURFACE)
        row.pack(fill="x", pady=3)
        tk.Label(row, text=key, bg=SURFACE, fg=TEXT_FAINT, font=self.f["small"], width=12, anchor="w").pack(side="left")
        tk.Label(row, text=value, bg=SURFACE, fg=TEXT_DIM, font=self.f["small"], anchor="w").pack(side="left")

    def _export_config(self) -> None:
        import json

        path = filedialog.asksaveasfilename(
            parent=self,
            title="导出配置",
            defaultextension=".json",
            initialfile="aiwatch-config.json",
            filetypes=[("JSON", "*.json")],
        )
        if not path:
            return
        try:
            payload = self.cfg.to_mapping()
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, ensure_ascii=False, indent=2)
            messagebox.showinfo("已导出", f"注意：文件里含 HTTP Token，别随便发人。\n{path}", parent=self)
        except (OSError, TypeError) as exc:
            messagebox.showerror("导出失败", str(exc), parent=self)

    def _import_config(self) -> None:
        import json

        path = filedialog.askopenfilename(
            parent=self,
            title="导入配置",
            filetypes=[("JSON", "*.json")],
        )
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as handle:
                payload = json.load(handle)
        except (OSError, ValueError) as exc:
            messagebox.showerror("读不了这个文件", str(exc), parent=self)
            return
        if not isinstance(payload, dict):
            messagebox.showerror("格式不对", "需要一个 JSON 对象", parent=self)
            return
        try:
            self.cfg = Config.from_mapping(payload)
        except (TypeError, ValueError, AttributeError) as exc:
            messagebox.showerror("导入失败", f"{type(exc).__name__}: {exc}", parent=self)
            return
        for key in list(self._pages):
            self._pages.pop(key).destroy()
        self._show("apps")
        self._status.configure(text="配置已导入，点「保存并应用」才生效")

    def _reset(self) -> None:
        if not messagebox.askyesno("还原默认", "把当前所有设置恢复成出厂默认？（不会立刻保存）", parent=self):
            return
        self.cfg = Config.defaults()
        for page in list(self._pages):
            self._pages.pop(page).destroy()
        self._show("apps")
