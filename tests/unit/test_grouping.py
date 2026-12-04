"""Grouping rules (feature 003, T011/T022, contracts/grouping-rules.md, data-model.md Group)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime, timedelta

import pytest

from laica.core import grouping as grouping_module
from laica.core.grouping import (
    BURST_GAP,
    HARD_GAP,
    S_ANCHOR,
    Grouping,
    suggest,
)
from laica.core.models import FileRole, Group, GroupOrigin, ImageFile, Item
from laica.core.similarity import compute_descriptor, similarity
from laica.core.subjects import SubjectSign
from tests.helpers import scenes

T0 = datetime(2026, 6, 1, 9, 0, 0)
FOLDER = "/photos"


def item(key: str, t: datetime | None) -> Item:
    return Item(base_key=key, display_name=key.upper(),
                files=[ImageFile(f"{key}.jpg", FileRole.JPEG, 100, 1)], capture_time=t)


def items_at(seconds: Sequence[float], prefix: str = "i", start: datetime = T0) -> list[Item]:
    return [item(f"{prefix}{n:03d}", start + timedelta(seconds=s)) for n, s in enumerate(seconds)]


def members(g: Grouping) -> list[tuple[str, ...]]:
    return [grp.members for grp in g.groups]


SAME = compute_descriptor(scenes.scene("bird", 1))
OTHER = compute_descriptor(scenes.scene("person", 2))


# -- time-only stage (rule 3) -------------------------------------------------------------------


def test_time_only_joins_within_burst_gap() -> None:
    its = items_at([0, 1, 1 + BURST_GAP, 2 * BURST_GAP + 6, 2 * BURST_GAP + 6.5])
    g = suggest(its, {}, folder=FOLDER)
    assert members(g) == [("i000", "i001", "i002"), ("i003", "i004")]
    assert all(grp.origin is GroupOrigin.SUGGESTED for grp in g.groups)


def test_every_item_in_exactly_one_group() -> None:
    its = items_at([0, 0.5, 5, 6, 30, 31, 32])
    g = suggest(its, {}, folder=FOLDER)
    flat = [k for m in members(g) for k in m]
    assert sorted(flat) == sorted(it.base_key for it in its)
    assert len(flat) == len(set(flat))
    for it in its:
        assert it.base_key in g.group_of(it.base_key).members


# -- refined stage (rule 4) ----------------------------------------------------------------------


def test_burst_stays_one_group() -> None:
    frames = [compute_descriptor(f) for f in scenes.burst(12, seed=3)]
    its = items_at([i * 0.2 for i in range(12)])
    g = suggest(its, {it.base_key: d for it, d in zip(its, frames, strict=True)}, folder=FOLDER)
    assert len(g.groups) == 1


def test_scene_change_within_a_second_splits() -> None:
    its = items_at([0, 0.3, 0.6, 0.9])
    descs = {"i000": SAME, "i001": SAME, "i002": OTHER, "i003": OTHER}
    assert members(suggest(its, descs, folder=FOLDER)) == [("i000", "i001"), ("i002", "i003")]


def test_long_pause_splits_even_if_alike() -> None:
    its = items_at([0, HARD_GAP + 30])
    assert len(suggest(its, {"i000": SAME, "i001": SAME}, folder=FOLDER).groups) == 2


def test_alike_photos_join_beyond_burst_gap_within_hard_gap() -> None:
    its = items_at([0, 60])
    assert len(suggest(its, {"i000": SAME, "i001": SAME}, folder=FOLDER).groups) == 1


def test_day_boundary_always_splits() -> None:
    its = [item("a", datetime(2026, 6, 1, 23, 59, 59)), item("b", datetime(2026, 6, 2, 0, 0, 0))]
    g = suggest(its, {"a": SAME, "b": SAME}, folder=FOLDER)
    assert members(g) == [("a",), ("b",)]
    assert [grp.day for grp in g.groups] == [date(2026, 6, 1), date(2026, 6, 2)]


def test_anchor_stops_a_slow_pan_from_chaining() -> None:
    frames = [compute_descriptor(f) for f in scenes.pan(30, step=10)]
    its = items_at([i * 5 for i in range(30)])
    descs = {it.base_key: d for it, d in zip(its, frames, strict=True)}
    g = suggest(its, descs, folder=FOLDER)
    assert len(g.groups) > 1
    for grp in g.groups:
        anchor = descs[grp.members[0]]
        assert all(similarity(anchor, descs[k]) >= S_ANCHOR for k in grp.members)


def test_unanalysed_day_uses_time_only() -> None:
    its = items_at([0, 1, 60])
    # i002 has not been analysed yet: the whole day stays time-only.
    g = suggest(its, {"i000": SAME, "i001": OTHER}, folder=FOLDER)
    assert members(g) == [("i000", "i001"), ("i002",)]


def test_unreadable_photo_is_single_unless_within_burst_gap() -> None:
    its = items_at([0, 1, 30])
    g = suggest(its, {"i000": SAME, "i001": None, "i002": None}, folder=FOLDER)
    assert members(g) == [("i000", "i001"), ("i002",)]


def test_missing_capture_time_is_a_single() -> None:
    its = [*items_at([0, 0.5]), item("zzz", None)]
    g = suggest(its, {}, folder=FOLDER)
    assert ("zzz",) in members(g)
    assert g.group_of("zzz").day is None


# -- user groups and stability (rules 5, 6, 8) -----------------------------------------------------


def _user(gid: str, keys: tuple[str, ...], name: str | None = None) -> Group:
    return Group(gid, FOLDER, name, GroupOrigin.USER, keys, T0.date())


def test_user_groups_are_hard_boundaries_and_never_grow() -> None:
    its = items_at([0, 0.5, 1, 1.5, 2])
    descs = {it.base_key: SAME for it in its}
    first = suggest(its, descs, folder=FOLDER)
    keep = Grouping([_user("u1", ("i001", "i002"), "Mine")], first.items)
    g = suggest(its, descs, keep=keep, folder=FOLDER)
    assert members(g) == [("i000",), ("i001", "i002"), ("i003", "i004")]
    assert g.group_of("i001").id == "u1" and g.group_of("i001").name == "Mine"
    # A new photo right after the user group joins the run after it, never the user group.
    more = [*its, item("i0025", T0 + timedelta(seconds=1.2))]
    descs["i0025"] = SAME
    g2 = suggest(more, descs, keep=g, folder=FOLDER)
    assert g2.group_of("i001").members == ("i001", "i002")


def test_missing_items_leave_their_user_group() -> None:
    its = items_at([0, 1, 2])
    keep = Grouping([_user("u1", ("i000", "i001", "i002"))], its)
    g = suggest(its[:2], {}, keep=keep, folder=FOLDER)
    assert g.group_of("i000").members == ("i000", "i001")


def test_unchanged_suggested_groups_keep_their_ids() -> None:
    its = items_at([0, 1, 40, 41])
    first = suggest(its, {}, folder=FOLDER)
    again = suggest(its, {}, keep=first, folder=FOLDER)
    assert [grp.id for grp in again.groups] == [grp.id for grp in first.groups]
    changed = suggest([*its, item("i9", T0 + timedelta(seconds=42))], {}, keep=first, folder=FOLDER)
    assert changed.groups[0].id == first.groups[0].id
    assert changed.groups[1].id != first.groups[1].id


def test_grouping_is_deterministic() -> None:
    frames = [compute_descriptor(f) for f in scenes.pan(8)]
    its = items_at([i * 3 for i in range(8)])
    descs = {it.base_key: d for it, d in zip(its, frames, strict=True)}
    assert members(suggest(its, descs, folder=FOLDER)) == members(suggest(list(reversed(its)), descs,
                                                                         folder=FOLDER))


def test_unanalysed_day_keeps_a_stored_suggestion_covering_it() -> None:
    its = items_at([0, 1, 60])
    stored = Grouping([Group("s1", FOLDER, None, GroupOrigin.SUGGESTED, ("i000", "i001", "i002"),
                             T0.date())], its)
    g = suggest(its, {"i000": SAME}, keep=stored, folder=FOLDER)
    assert members(g) == [("i000", "i001", "i002")]
    assert g.groups[0].id == "s1"


# -- order and names ---------------------------------------------------------------------------


def test_gallery_order_groups_by_start_then_members_by_time() -> None:
    its = [item("b", T0), item("a", T0), item("c", T0 + timedelta(seconds=40))]
    keep = Grouping([_user("u1", ("c", "b")), _user("u2", ("a",))], its)
    assert keep.ordered_items() == ["a", "b", "c"]
    assert [grp.id for grp in keep.groups] == ["u2", "u1"]
    assert keep.group_of("b").members == ("b", "c")


def test_suggested_names() -> None:
    its = [*items_at([0, 1]), *items_at([65], "s"), *items_at([0, 0.5], "n", T0 + timedelta(days=1))]
    g = suggest(its, {}, folder=FOLDER)
    names = [g.display_name(grp) for grp in g.groups]
    assert names == ["2026-06-01 09-00 Series 1", "2026-06-01 09-01-05", "2026-06-02 09-00 Series 1"]
    named = Grouping([_user("u", ("i000", "i001"), "Heron"), *g.groups[1:]], its)
    assert named.display_name(named.group_of("i000")) == "Heron"


@pytest.mark.parametrize("bad", ["", "   "])
def test_empty_user_name_falls_back_to_suggestion(bad: str) -> None:
    grp = _user("u", ("a",), bad)
    assert grp.name is None


# -- transitions (US2, T022, data-model.md Group transitions) --------------------------------------

from laica.core.grouping import merge, move, regroup_all, rename, split  # noqa: E402


def _three() -> Grouping:
    its = items_at([0, 0.5, 1, 30, 30.5, 60])
    return suggest(its, {}, folder=FOLDER)  # [i0 i1 i2] [i3 i4] [i5]


def test_merge_keeps_the_earlier_group() -> None:
    g = _three()
    a, b = g.groups[0], g.groups[1]
    new, change = merge(g, b, a)  # order of the arguments does not matter
    m = new.group_of("i003")
    assert m.id == a.id and m.members == ("i000", "i001", "i002", "i003", "i004")
    assert m.origin is GroupOrigin.USER
    assert change.before == (a, b) and change.after == (m,)
    assert change.label == "Merge groups"


@pytest.mark.parametrize(("first", "second", "expected"), [
    ("A", None, "A"), (None, "B", "B"), ("A", "B", "A"), (None, None, None)])
def test_merge_name_rule(first: str | None, second: str | None, expected: str | None) -> None:
    g = _three()
    a, b = g.groups[0], g.groups[1]
    from dataclasses import replace as dc_replace

    g = Grouping([dc_replace(a, name=first), dc_replace(b, name=second), g.groups[2]], g.items)
    new, _ = merge(g, g.groups[0], g.groups[1])
    assert new.groups[0].name == expected


def test_split_gives_the_second_part_a_new_group() -> None:
    g = _three()
    a = g.groups[0]
    g = Grouping([replace_name(a, "Heron"), *g.groups[1:]], g.items)
    new, change = split(g, g.groups[0], "i001")
    first, second = new.group_of("i000"), new.group_of("i001")
    assert first.id == a.id and first.members == ("i000",) and first.name == "Heron"
    assert second.id != a.id and second.members == ("i001", "i002") and second.name is None
    assert first.origin is second.origin is GroupOrigin.USER
    assert len(change.after) == 2
    with pytest.raises(ValueError):
        split(g, g.groups[0], "i000")  # not on a group's first photo


def replace_name(grp: Group, name: str | None) -> Group:
    from dataclasses import replace as dc_replace

    return dc_replace(grp, name=name)


def test_move_into_another_group_and_empty_groups_disappear() -> None:
    g = _three()
    new, change = move(g, ["i005"], g.groups[1])
    assert new.group_of("i005").members == ("i003", "i004", "i005")
    assert len(new.groups) == 2  # the emptied single is gone
    assert {grp.id for grp in change.before} == {g.groups[1].id, g.groups[2].id}
    assert all(grp.origin is GroupOrigin.USER for grp in change.after)


def test_move_into_a_new_group() -> None:
    g = _three()
    new, change = move(g, ["i001", "i002"], None)
    created = new.group_of("i001")
    assert created.members == ("i001", "i002") and created.origin is GroupOrigin.USER
    assert created.id not in {grp.id for grp in g.groups}
    assert new.group_of("i000").members == ("i000",)
    assert change.label == "Move to group"


def test_move_within_the_own_group_changes_nothing() -> None:
    g = _three()
    assert move(g, ["i001"], g.groups[0]) is None


def test_rename() -> None:
    g = _three()
    new, change = rename(g, g.groups[1], "  Heron take-off ")
    assert new.groups[1].name == "Heron take-off" and new.groups[1].origin is GroupOrigin.USER
    assert new.display_name(new.groups[1]) == "Heron take-off"
    back, _ = rename(new, new.groups[1], "")
    assert back.groups[1].name is None
    assert back.display_name(back.groups[1]).endswith("Series 2")
    assert change.label == "Rename group"


def test_regroup_all_discards_user_changes() -> None:
    g = _three()
    edited, _ = merge(g, g.groups[0], g.groups[1])
    fresh, change = regroup_all(edited, {})
    assert [grp.members for grp in fresh.groups] == [grp.members for grp in g.groups]
    assert all(grp.origin is GroupOrigin.SUGGESTED for grp in fresh.groups)
    assert change.before == tuple(edited.groups) and change.label == "Regroup"


def test_replaced_applies_a_change_both_ways() -> None:
    g = _three()
    new, change = merge(g, g.groups[0], g.groups[1])
    removed = tuple(grp.id for grp in change.before if grp.id not in {a.id for a in change.after})
    assert g.replaced(removed, change.after).groups == new.groups
    back = new.replaced((), change.before)
    assert back.groups == g.groups


def test_merge_many() -> None:
    from laica.core.grouping import merge_many

    g = _three()
    named = Grouping([g.groups[0], replace_name(g.groups[1], "Duck"), g.groups[2]], g.items)
    new, change = merge_many(named, [named.groups[2], named.groups[0], named.groups[1]])
    assert len(new.groups) == 1
    merged = new.groups[0]
    assert merged.id == g.groups[0].id and merged.name == "Duck" and merged.origin is GroupOrigin.USER
    assert merged.members == tuple(f"i{n:03d}" for n in range(6))
    assert len(change.before) == 3 and change.label == "Merge groups"
    assert merge_many(named, [named.groups[1], named.groups[1]]) is None


# -- rule 4b: subjects (feature 007, T025) -------------------------------------------------------


def _signs(kinds: dict[str, str | None]) -> dict[str, SubjectSign | None]:
    return {k: (SubjectSign({v: 1.0}) if v else SubjectSign({})) for k, v in kinds.items()}


def _look(monkeypatch: pytest.MonkeyPatch, pairs: dict[tuple[str, str], float], default: float = 0.9) -> dict:
    """Descriptors are the keys themselves; the look similarity comes from ``pairs``."""
    def fake(a: object, b: object) -> float:
        return pairs.get((str(a), str(b)), pairs.get((str(b), str(a)), default))

    monkeypatch.setattr(grouping_module, "similarity", fake)
    return {}


def _descs(its: Sequence[Item]) -> dict:
    return {it.base_key: it.base_key for it in its}  # type: ignore[misc]


def test_clear_change_within_burst_splits_only_when_the_look_differs(monkeypatch: pytest.MonkeyPatch) -> None:
    its = items_at([0, 3, 6])
    _look(monkeypatch, {("i000", "i001"): 0.60, ("i001", "i002"): 0.85})
    signs = _signs({"i000": "dog", "i001": "car", "i002": "bicycle"})
    g = suggest(its, _descs(its), folder=FOLDER, subjects=signs)
    # dog → car looks somewhat different (0.60 < 0.70): split; car → bicycle looks alike: stays
    assert members(g) == [("i000",), ("i001", "i002")]
    assert members(suggest(its, _descs(its), folder=FOLDER)) == [("i000", "i001", "i002")]  # without subjects


def test_clear_change_above_burst_always_splits(monkeypatch: pytest.MonkeyPatch) -> None:
    its = items_at([0, BURST_GAP + 5])
    _look(monkeypatch, {}, default=0.95)
    g = suggest(its, _descs(its), folder=FOLDER, subjects=_signs({"i000": "person", "i001": "dog"}))
    assert members(g) == [("i000",), ("i001",)]
    assert members(suggest(its, _descs(its), folder=FOLDER)) == [("i000", "i001")]


def test_same_subject_joins_with_a_lower_look_bar(monkeypatch: pytest.MonkeyPatch) -> None:
    its = items_at([0, BURST_GAP + 20])
    _look(monkeypatch, {}, default=0.65)  # below S_NEAR (0.75), above S_SAME (0.60)
    assert members(suggest(its, _descs(its), folder=FOLDER)) == [("i000",), ("i001",)]
    g = suggest(its, _descs(its), folder=FOLDER, subjects=_signs({"i000": "dog", "i001": "dog"}))
    assert members(g) == [("i000", "i001")]


def test_subject_leaving_a_burst_keeps_it_together(monkeypatch: pytest.MonkeyPatch) -> None:
    its = items_at([0, 1, 2])
    _look(monkeypatch, {}, default=0.9)
    signs = _signs({"i000": "dog", "i001": None, "i002": "dog"})  # middle frame: nothing known
    assert members(suggest(its, _descs(its), folder=FOLDER, subjects=signs)) == [("i000", "i001", "i002")]


def test_anchor_and_hard_gap_unchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    its = items_at([0, HARD_GAP + 1])
    _look(monkeypatch, {}, default=0.99)
    g = suggest(its, _descs(its), folder=FOLDER, subjects=_signs({"i000": "dog", "i001": "dog"}))
    assert members(g) == [("i000",), ("i001",)]


def test_day_without_all_subjects_uses_todays_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    its = items_at([0, BURST_GAP + 5])
    _look(monkeypatch, {}, default=0.95)
    g = suggest(its, _descs(its), folder=FOLDER, subjects=_signs({"i000": "person"}))  # i001 not analysed
    assert members(g) == [("i000", "i001")]


def test_user_groups_are_kept_with_subjects(monkeypatch: pytest.MonkeyPatch) -> None:
    its = items_at([0, 3, 6])
    _look(monkeypatch, {}, default=0.5)
    user = Group("u1", FOLDER, "Mine", GroupOrigin.USER, ("i000", "i001"), None)
    keep = Grouping([user, Group("s1", FOLDER, None, GroupOrigin.SUGGESTED, ("i002",), None)], its)
    signs = _signs({"i000": "dog", "i001": "car", "i002": "bus"})
    g = suggest(its, _descs(its), keep=keep, folder=FOLDER, subjects=signs)
    assert ("i000", "i001") in members(g)
    assert g.by_id("u1") is not None
