"""分屏布局计算测试。"""

from __future__ import annotations

import pytest

from aiwatch.core.layout import columns, fit_count, overflow_count
from aiwatch.core.models import Rect

WORK = Rect(0, 0, 1920, 1040)


def test_single_column_fills_work_area():
    assert columns(WORK, 1) == (WORK,)


def test_two_columns_have_no_gap_and_no_overlap():
    left, right = columns(WORK, 2)
    assert (left.left, left.right) == (0, 960)
    assert (right.left, right.right) == (960, 1920)
    assert left.height == right.height == WORK.height


def test_three_columns_cover_full_width_for_1080p():
    rects = columns(WORK, 3)
    assert [rect.width for rect in rects] == [640, 640, 640]
    assert rects[0].left == WORK.left
    assert rects[-1].right == WORK.right
    for previous, current in zip(rects, rects[1:]):
        assert previous.right == current.left


def test_odd_width_distributes_remainder_without_overlap():
    work = Rect(0, 0, 1920, 1040)
    rects = columns(Rect(0, 0, 1921, 1040), 3)
    assert rects[0].left == 0 and rects[-1].right == 1921
    assert sum(rect.width for rect in rects) == work.width + 1
    for previous, current in zip(rects, rects[1:]):
        assert previous.right == current.left


def test_columns_rejects_invalid_counts():
    with pytest.raises(ValueError):
        columns(WORK, 0)
    with pytest.raises(ValueError):
        columns(WORK, 4)


def test_fit_count_respects_min_width_and_cap():
    narrow = Rect(0, 0, 1000, 800)
    assert fit_count(narrow, 3, min_width=420) == 2
    assert fit_count(narrow, 1, min_width=420) == 1
    assert fit_count(WORK, 99, min_width=420) == 3


def test_overflow_count():
    assert overflow_count(2) == 0
    assert overflow_count(5) == 2
