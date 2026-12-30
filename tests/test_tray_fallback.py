"""托盘不可用时，关窗口不能把程序「藏没」。"""

from __future__ import annotations

import tkinter as tk

import pytest

from aiwatch.core.config import Config
from aiwatch.services.paths import Paths
from aiwatch.services.store import Store
from aiwatch.ui.main_window import MainWindow


@pytest.fixture()
def window(tmp_path):
    paths = Paths(tmp_path)
    paths.ensure()
    win = MainWindow(Config.defaults(), paths, Store(tmp_path / "aiwatch.db"))
    win.update_idletasks()
    yield win
    for widget in (win,):
        try:
            widget.destroy()
        except tk.TclError:
            pass


def test_hide_to_tray_iconifies_when_tray_unavailable(window) -> None:
    window.tray_available = False
    window.hide_to_tray()
    window.update_idletasks()
    assert window.state() in ("iconic", "normal")


def test_hide_to_tray_withdraws_when_tray_available(window) -> None:
    window.tray_available = True
    window.hide_to_tray()
    window.update_idletasks()
    assert window.state() == "withdrawn"
