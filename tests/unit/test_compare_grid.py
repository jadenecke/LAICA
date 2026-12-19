"""Feature 017: comparison page sizes (contracts/compare-grid.md)."""

from __future__ import annotations

from laica.ui.compare_view import GRID_SIZES, ComparisonSession, Source, grid_layout


def _session(n: int, per_page: int) -> ComparisonSession:
    s = ComparisonSession("g", Source.ALL, 1, [])
    s.set_candidates(Source.ALL, [f"k{i}" for i in range(n)])
    s.per_page = per_page
    return s


def test_sizes_and_layouts() -> None:
    assert GRID_SIZES == (1, 2, 4, 6, 9, 12, 16)
    assert grid_layout(4, 1.5) == (2, 2) and grid_layout(2, 1.0) == (2, 1) and grid_layout(1, 1.0) == (1, 1)
    assert grid_layout(9, 1.0) == (3, 3)
    assert grid_layout(16, 1.0) == (4, 4)
    cols, rows = grid_layout(12, 2.0)  # a wide window: more columns than rows
    assert cols * rows >= 12 and cols > rows
    cols, rows = grid_layout(6, 0.5)  # tall: more rows
    assert cols * rows >= 6 and rows > cols


def test_paging_by_size_and_focus_stays_on_the_page() -> None:
    s = _session(30, 9)
    assert s.shown() == [f"k{i}" for i in range(9)]
    assert s.page(+1) and s.first == 9 and s.focus == 9
    s.focus = 13
    s.set_per_page(4)
    assert s.first == 12 and s.focus in range(s.first, s.first + 4)
    s.set_per_page(16)
    assert s.first == 0 and len(s.shown()) == 16
    s.home_end(True)
    assert s.first == 14 and s.focus == 29


def test_rows_follow_the_layout() -> None:
    s = _session(30, 9)
    s.shape = 1.0
    s.move_focus(0, 1)  # down one row of three
    assert s.focus == 3
