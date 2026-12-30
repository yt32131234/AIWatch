"""从「正在运行的程序」里挑要监控的娱乐 App。

用户不用知道进程名长什么样：列表里直接选「抖音」「微信」「某浏览器窗口」，
我们把它翻译成 AppPreset（进程名 + 可选窗口标题正则）。
"""

from __future__ import annotations

import os
import tkinter as tk
import uuid
from dataclasses import dataclass
from typing import Any, Iterable, Sequence

from tkinter import messagebox, ttk

from ..core.config import AgentConfig, AppPreset
from ..core.matching import is_protected, matches
from ..core.models import WindowInfo
from ..services.windows import enumerate_windows
from .theme import ACCENT, BG, SURFACE, SURFACE_ALT, TEXT, TEXT_DIM, TEXT_FAINT


@dataclass(frozen=True)
class Candidate:
    """一个「可被监控的程序」——同一个 exe 的所有可见窗口合成一条。"""

    exe_name: str
    title: str
    pid: int
    hwnd: int
    class_name: str
    window_count: int

    @property
    def label(self) -> str:
        extra = f"  (+{self.window_count - 1} 个窗口)" if self.window_count > 1 else ""
        return f"{self.exe_name:<28}{self.title[:38]}{extra}"


def collect_candidates(
    agents: Sequence[AgentConfig] = (),
    own_exe: str = "aiwatch.exe",
    windows: Iterable[WindowInfo] | None = None,
) -> list[Candidate]:
    """列出可监控的窗口；智能体窗口、系统壳、自己都会被排除。"""
    source = list(windows) if windows is not None else enumerate_windows()
    own_pid = os.getpid()
    grouped: dict[str, list[WindowInfo]] = {}
    for window in source:
        if not window.visible or not window.title.strip():
            continue
        if is_protected(window) or window.pid == own_pid:
            continue
        exe = (window.exe_name or "").lower()
        if not exe or exe == own_exe:
            continue
        if agents and any(matches(agent, window) for agent in agents):
            continue  # 智能体窗口不是娱乐 App
        grouped.setdefault(exe, []).append(window)

    candidates: list[Candidate] = []
    for exe, items in grouped.items():
        first = items[0]
        candidates.append(
            Candidate(
                exe_name=exe,
                title=first.title.strip(),
                pid=first.pid,
                hwnd=first.hwnd,
                class_name=first.class_name,
                window_count=len(items),
            )
        )
    candidates.sort(key=lambda item: (-item.window_count, item.exe_name))
    return candidates


INVISIBLE = dict.fromkeys(map(ord, "\u200b\u200c\u200d\ufeff\u2060"))


def clean_title(title: str) -> str:
    """去掉零宽字符、压缩空白——标题正则里混进不可见字符会导致永远匹配不上。"""
    text = (title or "").translate(INVISIBLE)
    return " ".join(text.split()).strip()


def preset_from_candidate(candidate: Candidate, scope: str = "program") -> AppPreset:
    """program = 同程序的所有窗口都收；window = 只收这一个标题。"""
    if scope == "window":
        import re

        cleaned = clean_title(candidate.title)
        escaped = re.escape(cleaned) if cleaned else ".+"
        title_re = f"^{escaped}$"
        class_re = re.escape(candidate.class_name) if candidate.class_name else ".+"
        name = cleaned[:12] or candidate.exe_name.removesuffix(".exe")
    else:
        title_re = ".+"
        class_re = ".+"
        name = candidate.exe_name.removesuffix(".exe")
    return AppPreset(
        id=f"app-{uuid.uuid4().hex[:8]}",
        name=name,
        selected=True,
        process=[candidate.exe_name],
        class_re=class_re,
        title_re=title_re,
        path_hint=candidate.title if scope == "window" else "",
    )


def check_presets(presets: Sequence[AppPreset], windows: Iterable[WindowInfo] | None = None) -> dict[str, Any]:
    """返回 {hits, unmatched, sampled}；名字不叫 test_* 以免被 pytest 当成用例。"""
    source = [w for w in (windows if windows is not None else enumerate_windows()) if w.visible and w.title.strip()]
    hits: list[tuple[str, WindowInfo]] = []
    unmatched: list[AppPreset] = []
    for preset in presets:
        if not preset.selected:
            continue
        matched = [w for w in source if matches(preset, w)]
        if matched:
            hits.extend((preset.name, window) for window in matched)
        else:
            unmatched.append(preset)
    return {"hits": hits, "unmatched": unmatched, "sampled": source}


class AppPickerDialog(tk.Toplevel):
    """多选窗口 → 生成 AppPreset 列表；`result` 为 None 表示取消。"""

    def __init__(self, master: tk.Misc, candidates: Sequence[Candidate], font: dict[str, Any] | None = None) -> None:
        super().__init__(master)
        self.title("选择要监控的娱乐 App")
        self.configure(bg=BG)
        self.geometry("720x560")
        self.transient(master)
        self.resizable(True, True)
        self.result: list[AppPreset] | None = None
        self._font = font or {}

        self._candidates = list(candidates)
        self._filtered: list[Candidate] = list(candidates)

        head = tk.LabelFrame(
            self, text=" 1) 勾选要监控的程序（可多选；AI 完成时这些窗口会被收起） ",
            bg=BG, fg=TEXT_DIM, bd=0,
        )
        head.pack(fill="both", expand=True, padx=14, pady=(12, 6))

        search_bar = tk.Frame(head, bg=BG)
        search_bar.pack(fill="x", padx=8, pady=(8, 6))
        tk.Label(search_bar, text="搜索", bg=BG, fg=TEXT_FAINT).pack(side="left")
        self._query = tk.StringVar()
        entry = ttk.Entry(search_bar, textvariable=self._query, width=28)
        entry.pack(side="left", padx=6)
        self._query.trace_add("write", lambda *_: self._render())
        ttk.Button(search_bar, text="刷新列表", style="Ghost.TButton", command=self._reload).pack(side="left", padx=6)
        tk.Label(search_bar, text="（只列出当前有可见窗口的程序）", bg=BG, fg=TEXT_FAINT, font=self._font.get("tiny")).pack(
            side="left"
        )

        list_wrap = tk.Frame(head, bg=SURFACE)
        list_wrap.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self._list = tk.Listbox(
            list_wrap, bg=SURFACE_ALT, fg=TEXT, selectbackground=ACCENT, selectforeground="#04121a",
            bd=0, highlightthickness=0, activestyle="none", selectmode="extended",
        )
        self._list.pack(side="left", fill="both", expand=True)
        scrollbar = ttk.Scrollbar(list_wrap, orient="vertical", command=self._list.yview)
        scrollbar.pack(side="right", fill="y")
        self._list.configure(yscrollcommand=scrollbar.set)

        scope_box = tk.Frame(self, bg=BG)
        scope_box.pack(fill="x", padx=22, pady=(0, 6))
        tk.Label(scope_box, text="2) 监控范围", bg=BG, fg=TEXT_DIM).pack(side="left")
        self._scope = tk.StringVar(value="program")
        ttk.Radiobutton(scope_box, text="整个程序（同程序的所有窗口都收）", variable=self._scope, value="program").pack(
            side="left", padx=(10, 16)
        )
        ttk.Radiobutton(scope_box, text="只收选中的那个窗口", variable=self._scope, value="window").pack(side="left")

        buttons = tk.Frame(self, bg=BG)
        buttons.pack(fill="x", padx=14, pady=(4, 14))
        ttk.Button(buttons, text="取消", style="Ghost.TButton", command=self._cancel).pack(side="right")
        ttk.Button(buttons, text="加入监控列表", style="Accent.TButton", command=self._accept).pack(side="right", padx=8)

        self._render()
        self.bind("<Escape>", lambda _event: self._cancel())
        try:
            self.grab_set()
        except tk.TclError:
            pass

    # ------------------------------------------------------------------ 内部
    def _reload(self) -> None:
        self._candidates = collect_candidates()
        self._render()

    def _render(self) -> None:
        query = self._query.get().strip().lower()
        self._filtered = [
            item for item in self._candidates if not query or query in item.exe_name or query in item.title.lower()
        ]
        self._list.delete(0, "end")
        for item in self._filtered:
            self._list.insert("end", item.label)
        if not self._filtered:
            self._list.insert("end", "（没有可选的程序：先把娱乐 App 打开，或点「刷新列表」）")

    def _accept(self) -> None:
        indexes = [index for index in self._list.curselection() if index < len(self._filtered)]
        if not indexes:
            messagebox.showinfo("还没选", "先在列表里点一个（按住 Ctrl 可多选）", parent=self)
            return
        scope = self._scope.get()
        self.result = [preset_from_candidate(self._filtered[index], scope=scope) for index in indexes]
        self.destroy()

    def _cancel(self) -> None:
        self.result = None
        self.destroy()
