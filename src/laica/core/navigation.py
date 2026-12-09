"""Jump to the next or previous unmarked photo (feature 002 US3, research H8). No Qt."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Literal

from laica.core.models import Mark


def find_unmarked(marks: Sequence[Mark], start: int, direction: Literal[-1, 1]) -> int | None:
    """Index of the next item without a mark after ``start`` (before it for ``-1``), wrapping
    around; the item at ``start`` is checked last. ``None`` if every item is marked."""
    n = len(marks)
    if n == 0:
        return None
    if not 0 <= start < n:  # nothing selected: begin just outside the list
        start = -1 if direction > 0 else n
    for step in range(1, n + 1):
        i = (start + direction * step) % n
        if marks[i] is Mark.NONE:
            return i
    return None


def next_undecided(marks: Sequence[Mark], start: int) -> int | None:
    """Auto-advance target (feature 009, research R6): the next photo after ``start`` that is
    neither kept nor rejected, wrapping to an earlier one; never ``start`` itself. ``None`` when
    every other photo is decided."""
    i = find_unmarked(marks, start, 1)
    return None if i is None or i == start else i
