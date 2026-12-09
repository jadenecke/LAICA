"""Jump to the next / previous unmarked photo (US3, research H8; T030)."""

from __future__ import annotations

from laica.core.models import Mark
from laica.core.navigation import find_unmarked

K, R, N = Mark.KEEP, Mark.REJECT, Mark.NONE


def test_forward_and_backward() -> None:
    marks = [K, N, R, R, N, K]
    assert find_unmarked(marks, 0, +1) == 1
    assert find_unmarked(marks, 1, +1) == 4  # the current item is skipped
    assert find_unmarked(marks, 4, -1) == 1


def test_wraps_around() -> None:
    marks = [N, K, K, N, K]
    assert find_unmarked(marks, 3, +1) == 0
    assert find_unmarked(marks, 0, -1) == 3


def test_only_current_unmarked_returns_it() -> None:
    assert find_unmarked([K, N, K], 1, +1) == 1


def test_none_left() -> None:
    assert find_unmarked([K, R, K], 0, +1) is None
    assert find_unmarked([], 0, +1) is None


def test_start_outside_range() -> None:
    assert find_unmarked([K, N], -1, +1) == 1  # nothing selected yet
    assert find_unmarked([N, K], 5, -1) == 0


# -- feature 009: auto-advance to the next undecided photo ----------------------------------------


def test_next_undecided_skips_decided_and_wraps() -> None:
    from laica.core.navigation import next_undecided

    K, X, N = Mark.KEEP, Mark.REJECT, Mark.NONE
    assert next_undecided([N, K, X, N], 0) == 3
    assert next_undecided([N, K, N, K], 2) == 0  # wraps to an earlier undecided photo
    assert next_undecided([N, K, X], 0) is None  # the current one is never the target
    assert next_undecided([K, K], 0) is None
    assert next_undecided([], 0) is None
