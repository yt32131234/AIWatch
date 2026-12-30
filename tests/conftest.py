"""测试公共配置：把项目根塞进 sys.path，并提供不依赖 pytest.tmpdir 的临时目录。"""

from __future__ import annotations

import pathlib
import shutil
import sys
import uuid

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

WORKTMP = ROOT / "worktmp"


@pytest.fixture
def tmp_path():
    """用 worktmp 下的扁平临时目录替代 pytest 内置实现（沙箱内嵌套目录受限）。"""
    WORKTMP.mkdir(parents=True, exist_ok=True)
    directory = WORKTMP / f"t-{uuid.uuid4().hex[:10]}"
    directory.mkdir(parents=False, exist_ok=True)  # 默认 mode 0o777，确保沙箱下可写
    try:
        yield directory
    finally:
        shutil.rmtree(directory, ignore_errors=True)
