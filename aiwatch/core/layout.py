"""分屏布局计算：纯函数，可在无 GUI 环境单测。"""

from __future__ import annotations

from .constants import MAX_SPLIT, MIN_COLUMN_WIDTH
from .models import Rect


def columns(work: Rect, count: int) -> tuple[Rect, ...]:
    """把工作区按列等分。

    横向像素不能被 count 整除时余数摊给左侧列（宽度交替 +1），
    保证所有列既不重叠也不留缝，且第一列从 work.left 开始。
    """
    if count < 1:
        raise ValueError(f"列数必须 >= 1，收到 {count}")
    if count > MAX_SPLIT:
        raise ValueError(f"列数超过上限 {MAX_SPLIT}，收到 {count}")
    rects: list[Rect] = []
    for index in range(count):
        left = work.left + (work.width * index) // count
        right = work.left + (work.width * (index + 1)) // count
        rects.append(Rect(left, work.top, right, work.bottom))
    return tuple(rects)


def fit_count(work: Rect, requested: int, min_width: int = MIN_COLUMN_WIDTH) -> int:
    """按最小可读宽度收敛分屏数，至少 1 列。"""
    if requested < 1:
        return 1
    if min_width <= 0:
        return min(requested, MAX_SPLIT)
    usable = max(1, work.width // min_width)
    return max(1, min(requested, MAX_SPLIT, usable))


def overflow_count(count: int) -> int:
    """超出一屏能力的智能体数量（用于提示「另有 N 个已完成未展示」）。"""
    return max(0, count - MAX_SPLIT)
