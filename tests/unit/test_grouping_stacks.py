"""Grouping treats a stack as one unit (feature 004 US2, T029; FR-012, research T8)."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from laica.core.grouping import move, split, suggest
from laica.core.models import FileRole, ImageFile, Item, Stack, StackKind, StackOrigin
from laica.core.similarity import Descriptor, compute_descriptor
from tests.helpers import scenes

T0 = datetime(2026, 11, 30, 22, 58, 0)


def item(key: str, t: float) -> Item:
    return Item(key, key, [ImageFile(f"{key}.jpg", FileRole.JPEG, 100, 1)], capture_time=T0 + timedelta(seconds=t))


def stack(*members: str) -> Stack:
    return Stack("s-" + members[0], "/f", StackKind.FOCUS_BRACKET, members, members[0], StackOrigin.CAMERA)


def test_no_group_boundary_inside_a_stack_by_time() -> None:
    # A slow focus bracket (gaps above the burst gap) would be cut by time alone.
    items = [item(f"f{i}", i * 15.0) for i in range(4)] + [item("x", 200)]
    st = stack("f0", "f1", "f2", "f3")
    g = suggest(items, {}, folder="/f", stacks=[st])
    assert [grp.members for grp in g.groups] == [("f0", "f1", "f2", "f3"), ("x",)]
    plain = suggest(items, {}, folder="/f")
    assert len(plain.groups) == 5


def test_no_boundary_inside_a_stack_by_similarity() -> None:
    """An exposure bracket's frames look different; the cover represents the stack."""
    base = scenes.scene("forest", 1)
    dark = base.point(lambda v: v // 6)
    bright = base.point(lambda v: min(255, v * 3))
    other = scenes.scene("water", 7)
    descs: dict[str, Descriptor | None] = {
        "b0": compute_descriptor(base), "b1": compute_descriptor(bright), "b2": compute_descriptor(dark),
        "n": compute_descriptor(base), "o": compute_descriptor(other),
    }
    items = [item("b0", 0), item("b1", 0.3), item("b2", 0.6), item("n", 3), item("o", 6)]
    st = Stack("s", "/f", StackKind.EXPOSURE_BRACKET, ("b0", "b1", "b2"), "b0", StackOrigin.CAMERA)
    g = suggest(items, descs, folder="/f", stacks=[st])
    assert g.group_of("b0") is g.group_of("b2")
    # The next photo is compared with the bracket's cover (same scene), not its darkest frame.
    assert g.group_of("n") is g.group_of("b0")
    assert g.group_of("o") is not g.group_of("b0")


def test_moving_a_member_moves_the_stack() -> None:
    items = [item("a", 0), item("b", 1), item("c", 2), item("d", 300)]
    st = stack("b", "c")
    g = suggest(items, {}, folder="/f", stacks=[st])
    target = g.group_of("d")
    result = move(g, ["b"], target, stacks=[st])
    assert result is not None
    g2, _change = result
    assert set(g2.group_of("d").members) == {"b", "c", "d"} and g2.group_of("a").members == ("a",)


def test_split_inside_a_stack_moves_to_its_start() -> None:
    items = [item("a", 0), item("b", 1), item("c", 2), item("d", 3)]
    st = stack("b", "c")
    g = suggest(items, {}, folder="/f", stacks=[st])
    (grp,) = g.groups
    g2, _ = split(g, grp, "c", stacks=[st])
    assert [x.members for x in g2.groups] == [("a",), ("b", "c", "d")]
    with pytest.raises(ValueError, match="first"):
        split(g, grp, "a", stacks=[st])
