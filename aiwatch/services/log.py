"""日志：文件轮转 + 控制台（仅开发时）。"""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from ..core.constants import LOG_BACKUP_COUNT, LOG_MAX_BYTES

_FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"
_DATEFMT = "%Y-%m-%d %H:%M:%S"


def setup(logs_dir: Path, console: bool = False, level: int = logging.INFO) -> logging.Logger:
    """初始化根日志；重复调用不会叠加 handler。"""
    root = logging.getLogger()
    root.setLevel(level)
    if getattr(root, "_aiwatch_ready", False):
        return root
    formatter = logging.Formatter(_FORMAT, _DATEFMT)

    # 日志目录写不进去（只读介质、组策略、别的账户占着）也不能让 App 起不来
    file_handler: logging.Handler | None = None
    try:
        logs_dir.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            logs_dir / "aiwatch.log",
            maxBytes=LOG_MAX_BYTES,
            backupCount=LOG_BACKUP_COUNT,
            encoding="utf-8",
        )
        file_handler.setFormatter(formatter)
        root.addHandler(file_handler)
    except OSError as exc:
        file_handler = None
        logging.getLogger("aiwatch").warning("日志文件不可写，改为只输出到控制台/内存：%s", exc)

    if console and sys.stderr is not None:
        stream = logging.StreamHandler(sys.stderr)
        stream.setFormatter(formatter)
        root.addHandler(stream)

    root._aiwatch_ready = True  # type: ignore[attr-defined]
    return root


def install_excepthook(logger: logging.Logger) -> None:
    """未捕获异常的兜底日志，避免进程静默消失。"""
    import threading
    import traceback

    def _hook(exc_type, exc_value, exc_tb):  # noqa: ANN001
        text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        logger.critical("未捕获异常:\n%s", text)

    sys.excepthook = _hook

    def _thread_hook(args):  # noqa: ANN001
        logger.critical(
            "线程 %s 未捕获异常:\n%s",
            getattr(args.thread, "name", "?"),
            "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)),
        )

    threading.excepthook = _thread_hook
