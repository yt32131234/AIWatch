"""回归：设置窗口所有页面都必须能「保存」，不能因为没打开过某页就炸 AttributeError。"""

from __future__ import annotations

import tkinter as tk
from pathlib import Path

import pytest

from aiwatch.core.config import Config, load
from aiwatch.services.paths import Paths
from aiwatch.ui import settings_window as sw


@pytest.fixture()
def master(tmp_path: Path):
    tk_mod = pytest.importorskip("tkinter")
    try:
        root = tk_mod.Tk()
    except tk_mod.TclError:  # 没有显示环境
        pytest.skip("no display")
    root.geometry("200x120+2600+2600")
    paths = Paths(root=tmp_path)
    paths.ensure()
    root.paths = paths  # type: ignore[attr-defined]
    root.config_data = load(paths.root)  # type: ignore[attr-defined]
    root.applied = []  # type: ignore[attr-defined]

    def apply_config(cfg: Config) -> None:
        root.config_data = cfg  # type: ignore[attr-defined]
        root.applied.append(cfg)  # type: ignore[attr-defined]

    root.apply_config = apply_config  # type: ignore[attr-defined]
    root.update()
    yield root
    root.destroy()


def test_every_page_builds_and_collects(master, monkeypatch) -> None:
    from aiwatch.services import autostart as autostart_mod

    monkeypatch.setattr(sw.messagebox, "showerror", lambda *a, **k: None)
    monkeypatch.setattr(autostart_mod, "apply", lambda enabled: (True, "test"))

    win = sw.SettingsWindow(master)
    win.update()
    try:
        for key, _label in sw.SECTIONS:
            assert key in win._pages, f"页面 {key} 没有预先构建"
            win._show(key)
            errors = win._collect()
            assert errors == [], f"{key} 收集配置报错：{errors}"
    finally:
        win.destroy()


def test_save_from_any_page_without_visiting_others(master, monkeypatch) -> None:
    from aiwatch.services import autostart as autostart_mod

    monkeypatch.setattr(sw.messagebox, "showerror", lambda *a, **k: None)
    monkeypatch.setattr(autostart_mod, "apply", lambda enabled: (True, "test"))
    for key, _label in sw.SECTIONS:
        win = sw.SettingsWindow(master)
        win.update()
        try:
            win._show(key)
            win._save()
            assert not win.winfo_exists(), f"{key} 保存没关闭窗口（可能弹了错误框）"
        finally:
            try:
                win.destroy()
            except Exception:
                pass
