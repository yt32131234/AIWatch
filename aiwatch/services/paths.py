"""路径约定：数据目录、日志、hook、数据库、快照。

默认 %LOCALAPPDATA%\\AIWatch\\，可用环境变量 AIWATCH_HOME 覆盖（便携/测试用）。
"""

from __future__ import annotations

import os
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

APP_DIR_NAME = "AIWatch2"


@dataclass(frozen=True, slots=True)
class Paths:
    root: Path
    #: 所有常规位置都不可写时，退化成临时目录：能用，但不保证持久化
    ephemeral: bool = False

    @property
    def logs(self) -> Path:
        return self.root / "logs"

    @property
    def hooks(self) -> Path:
        return self.root / "hooks"

    @property
    def db(self) -> Path:
        return self.root / "aiwatch.db"

    @property
    def crash_log(self) -> Path:
        return self.logs / "crash.log"

    def ensure(self) -> "Paths":
        for candidate in (self.root, self.logs, self.hooks):
            candidate.mkdir(parents=True, exist_ok=True)
        return self


def _portable_root() -> Path:
    """绿色版习惯：优先挨着 exe 放 data/（装进 Program Files 时会自动跳过）。"""
    if getattr(sys, "frozen", False):
        base = Path(sys.executable).resolve().parent
    else:
        base = Path(__file__).resolve().parents[2]
    return base / "data"


def _candidates() -> list[Path]:
    roots: list[Path] = []
    for env in ("LOCALAPPDATA", "APPDATA"):
        value = os.environ.get(env, "").strip()
        if value:
            roots.append(Path(value) / APP_DIR_NAME)
    roots.append(_portable_root())
    for env in ("TEMP", "TMP"):
        value = os.environ.get(env, "").strip()
        if value:
            roots.append(Path(value) / APP_DIR_NAME)
    roots.append(Path.home() / ".aiwatch")
    return roots


def data_root() -> Path:
    """首选数据目录（兼容旧调用）；真正可写性由 resolve() 负责。"""
    override = os.environ.get("AIWATCH2_HOME", "").strip() or os.environ.get("AIWATCH_HOME", "").strip()
    if override:
        return Path(override).expanduser()
    candidates = _candidates()
    return candidates[0] if candidates else Path.home() / ".aiwatch"


def writable(root: Path) -> bool:
    """真的建一个临时文件来判断可写——只看目录存在会被 ACL 骗过去。"""
    try:
        root.mkdir(parents=True, exist_ok=True)
        probe = root / ".aiwatch-probe.tmp"
        probe.write_text("x", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def resolve() -> Paths:
    override = os.environ.get("AIWATCH2_HOME", "").strip() or os.environ.get("AIWATCH_HOME", "").strip()
    if override:
        paths = Paths(Path(override).expanduser())
        try:
            paths.ensure()
            if not writable(paths.root):
                raise OSError("目录存在但写不进去")
        except OSError as exc:
            raise RuntimeError(
                f"AIWATCH_HOME 指向的目录不可用：{paths.root}（{exc}）"
            ) from exc
        return paths
    errors: list[str] = []
    for candidate in _candidates():
        if not writable(candidate):
            errors.append(f"{candidate}: 不可写")
            continue
        try:
            paths = Paths(candidate)
            paths.ensure()
            return paths
        except OSError as exc:
            errors.append(f"{candidate}: {exc}")

    # 全都不可写（典型场景：从受限的沙箱终端里启动）——不要崩，
    # 退化成临时目录继续跑，并让上层提示"本次不保存配置/日志"。
    try:
        fallback = Path(tempfile.mkdtemp(prefix="AIWatch-"))
        paths = Paths(fallback, ephemeral=True)
        paths.ensure()
        return paths
    except OSError as exc:
        errors.append(f"临时目录: {exc}")
    raise RuntimeError(
        "找不到可写的数据目录（可用环境变量 AIWATCH_HOME 或 --data-dir 指定）。逐个尝试结果：\n"
        + "\n".join(errors)
    )
