"""Dedicated Tk thread hosting the floating completion HUD."""
from __future__ import annotations

import logging
import queue
import threading
from typing import Callable

log = logging.getLogger(__name__)


class HudService:
    def __init__(self, on_click: Callable[[], None] | None = None, on_double_click: Callable[[], None] | None = None,
                 seconds: float = 6.0) -> None:
        self.on_click = on_click
        self.on_double_click = on_double_click
        self.seconds = seconds
        self._queue: "queue.Queue[tuple[str, str] | None]" = queue.Queue()
        self._thread: threading.Thread | None = None
        self.ok = False

    def start(self) -> bool:
        if self._thread is not None and self._thread.is_alive():
            return True
        self._thread = threading.Thread(target=self._run, name="HudThread", daemon=True)
        self._thread.start()
        return True

    def show(self, text: str, level: str = "alert") -> None:
        self._queue.put((text, level))

    def stop(self) -> None:
        self._queue.put(None)

    def _run(self) -> None:
        try:
            import tkinter as tk

            from .hud import FloatingHUD

            root = tk.Tk()
            root.withdraw()
            hud = FloatingHUD(root, on_click=self.on_click, on_double_click=self.on_double_click, seconds=self.seconds)
            self.ok = True

            def drain() -> None:
                try:
                    while True:
                        item = self._queue.get_nowait()
                        if item is None:
                            root.quit()
                            return
                        hud.show(item[0], item[1])
                except queue.Empty:
                    pass
                root.after(120, drain)

            root.after(120, drain)
            root.mainloop()
            try:
                root.destroy()
            except Exception:
                pass
        except Exception:
            log.exception("HUD thread failed")
        finally:
            self.ok = False
