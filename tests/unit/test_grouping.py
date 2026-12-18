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
from tests.helpers import content_vectors as cv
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


# -- rule 4c: content (feature 011, T006 / T007 / T009) ------------------------------------------


def _version4_cases() -> list[tuple[list[Item], dict]]:
    its = items_at([0, 0.3, 0.6, 0.9, BURST_GAP + 5, HARD_GAP + 200])
    descs = {"i000": SAME, "i001": SAME, "i002": OTHER, "i003": OTHER, "i004": OTHER, "i005": SAME}
    frames = [compute_descriptor(f) for f in scenes.burst(6, seed=4)]
    burst = items_at([i * 0.5 for i in range(6)], prefix="b")
    return [(its, descs), (burst, {it.base_key: d for it, d in zip(burst, frames, strict=True)})]


def test_without_content_grouping_is_version_4() -> None:
    for its, descs in _version4_cases():
        before = members(suggest(its, descs, folder=FOLDER))
        assert members(suggest(its, descs, folder=FOLDER, content=None)) == before
        partly = cv.chain([its[0].base_key, its[1].base_key], [0.2])  # the day is not content-ready
        assert members(suggest(its, descs, folder=FOLDER, content=partly)) == before


def test_same_scene_other_framing_joins(monkeypatch: pytest.MonkeyPatch) -> None:
    its = items_at([0, 60])
    _look(monkeypatch, {}, default=grouping_module.S_CONTENT_LOOK + 0.02)  # below S_NEAR: version 4 splits
    assert members(suggest(its, _descs(its), folder=FOLDER)) == [("i000",), ("i001",)]
    same = cv.chain(["i000", "i001"], [grouping_module.C_SAME + 0.02])
    assert members(suggest(its, _descs(its), folder=FOLDER, content=same)) == [("i000", "i001")]
    other = cv.chain(["i000", "i001"], [grouping_module.C_SAME - 0.05])  # not the same scene: still split
    assert members(suggest(its, _descs(its), folder=FOLDER, content=other)) == [("i000",), ("i001",)]


def test_content_join_still_needs_some_look(monkeypatch: pytest.MonkeyPatch) -> None:
    its = items_at([0, 60])
    _look(monkeypatch, {}, default=grouping_module.S_CONTENT_LOOK - 0.05)
    same = cv.chain(["i000", "i001"], [0.99])
    assert members(suggest(its, _descs(its), folder=FOLDER, content=same)) == [("i000",), ("i001",)]


def test_content_join_keeps_the_look_anchor_and_the_gap(monkeypatch: pytest.MonkeyPatch) -> None:
    its = items_at([0, 30, 60])
    _look(monkeypatch, {("i000", "i002"): S_ANCHOR - 0.05}, default=0.60)
    same = cv.chain(["i000", "i001", "i002"], [0.99, 0.99])
    assert members(suggest(its, _descs(its), folder=FOLDER, content=same)) == [("i000", "i001"), ("i002",)]
    far = items_at([0, grouping_module.C_GAP + 1])
    _look(monkeypatch, {}, default=0.6)
    assert members(suggest(far, _descs(far), folder=FOLDER, content=cv.chain(["i000", "i001"], [0.99]))) == [
        ("i000",), ("i001",)]


def test_content_drift_does_not_chain(monkeypatch: pytest.MonkeyPatch) -> None:
    keys = [f"i{n:03d}" for n in range(6)]
    its = items_at([n * 20 for n in range(6)])
    _look(monkeypatch, {}, default=0.6)  # look alone splits every pair (gap > BURST_GAP, < S_NEAR)
    drift = cv.chain(keys, [0.90] * 5)  # each step the same scene, but drifting from the first
    groups = members(suggest(its, _descs(its), folder=FOLDER, content=drift))
    assert len(groups) > 1 and groups[0][0] == "i000"
    for g in groups:
        first = drift[g[0]]
        assert all(float(first @ drift[k]) >= grouping_module.C_ANCHOR for k in g)  # type: ignore[operator]


def test_missing_vector_falls_back_to_version_4(monkeypatch: pytest.MonkeyPatch) -> None:
    its = items_at([0, 60])
    _look(monkeypatch, {}, default=0.60)
    content = {"i000": cv.at(0.0), "i001": None}  # described but unreadable
    assert members(suggest(its, _descs(its), folder=FOLDER, content=content)) == [("i000",), ("i001",)]


def test_clear_content_change_splits_unless_a_look_alike_burst(monkeypatch: pytest.MonkeyPatch) -> None:
    its = items_at([0, 5])
    _look(monkeypatch, {}, default=0.80)  # within BURST_GAP, look ≥ S_BURST: version 4 joins
    changed = cv.chain(["i000", "i001"], [grouping_module.C_CHANGE - 0.1])
    assert members(suggest(its, _descs(its), folder=FOLDER)) == [("i000", "i001")]
    look = grouping_module.S_CHANGE_LOOK
    _look(monkeypatch, {}, default=look - 0.05)
    assert members(suggest(its, _descs(its), folder=FOLDER, content=changed)) == [("i000",), ("i001",)]
    _look(monkeypatch, {}, default=look + 0.05)  # nearly the same look in a burst: the subject left
    assert members(suggest(its, _descs(its), folder=FOLDER, content=changed)) == [("i000", "i001")]
    later = items_at([0, BURST_GAP + 5])
    _look(monkeypatch, {}, default=0.95)
    assert members(suggest(later, _descs(later), folder=FOLDER, content=changed)) == [("i000",), ("i001",)]


def test_content_and_subjects_combine(monkeypatch: pytest.MonkeyPatch) -> None:
    its = items_at([0, BURST_GAP + 5])
    _look(monkeypatch, {}, default=0.95)
    same = cv.chain(["i000", "i001"], [0.99])
    signs = _signs({"i000": "person", "i001": "dog"})  # clear change of subject
    assert members(suggest(its, _descs(its), folder=FOLDER, subjects=signs, content=same)) == [("i000",), ("i001",)]
    _look(monkeypatch, {}, default=0.58)  # below S_SAME (0.60), above S_CONTENT_LOOK
    dogs = _signs({"i000": "dog", "i001": "dog"})
    assert members(suggest(its, _descs(its), folder=FOLDER, subjects=dogs, content=same)) == [("i000", "i001")]
    changed = cv.chain(["i000", "i001"], [grouping_module.C_CHANGE - 0.1])
    _look(monkeypatch, {}, default=0.65)  # same subject relaxes the look bar (rule 4b) …
    assert members(suggest(its, _descs(its), folder=FOLDER, subjects=dogs)) == [("i000", "i001")]
    # … but a clear change of content splits
    assert members(suggest(its, _descs(its), folder=FOLDER, subjects=dogs, content=changed)) == [
        ("i000",), ("i001",)]


def test_content_join_inside_stacks_and_user_groups(monkeypatch: pytest.MonkeyPatch) -> None:
    its = items_at([0, 3, 6])
    _look(monkeypatch, {}, default=0.5)
    user = Group("u1", FOLDER, "Mine", GroupOrigin.USER, ("i000", "i001"), None)
    keep = Grouping([user, Group("s1", FOLDER, None, GroupOrigin.SUGGESTED, ("i002",), None)], its)
    changed = cv.chain(["i000", "i001", "i002"], [0.3, 0.99])  # the user's group joins a clear change
    g = suggest(its, _descs(its), keep=keep, folder=FOLDER, content=changed)
    assert ("i000", "i001") in members(g) and g.by_id("u1") is not None


def test_strong_content_can_veto_a_subject_change(monkeypatch: pytest.MonkeyPatch) -> None:
    its = items_at([0, BURST_GAP + 5])
    _look(monkeypatch, {}, default=0.95)
    same = cv.chain(["i000", "i001"], [0.97])
    signs = _signs({"i000": "chair", "i001": "couch"})  # the detector names one subject twice differently
    split = [("i000",), ("i001",)]
    assert members(suggest(its, _descs(its), folder=FOLDER, subjects=signs, content=same)) == split  # default: off
    veto = grouping_module.Thresholds(c_keep=0.95)
    assert members(suggest(its, _descs(its), folder=FOLDER, subjects=signs, content=same, thresholds=veto)) == [
        ("i000", "i001")]


# -- feature 012: folders (contracts/folder-order.md, rule 0) ---------------------------------


def sub_item(folder: str, name: str, t: datetime | None) -> Item:
    prefix = f"{folder}/" if folder else ""
    return Item((prefix + name).lower(), name, [ImageFile(f"{prefix}{name}.JPG", FileRole.JPEG, 1, 1)], t)


def test_rule0_photos_of_two_folders_never_share_a_group() -> None:
    a = [sub_item("Card2", f"A{i}", T0 + timedelta(seconds=i)) for i in range(3)]
    b = [sub_item("Card10", f"B{i}", T0 + timedelta(seconds=i)) for i in range(3)]  # the same seconds
    own = [sub_item("", f"O{i}", T0 + timedelta(seconds=i)) for i in range(2)]
    descs = {it.base_key: SAME for it in a + b + own}
    g = suggest(a + b + own, descs, folder=FOLDER)
    assert members(g) == [("o0", "o1"), ("card2/a0", "card2/a1", "card2/a2"), ("card10/b0", "card10/b1", "card10/b2")]
    for grp in g.groups:
        assert len({g.folder_of(k) for k in grp.members}) == 1
    # "Series n" counts per folder and day: each folder's first group is Series 1.
    assert {g.suggested_name(grp).rsplit(" ", 1)[-1] for grp in g.groups} == {"1"}


def test_rule0_days_split_inside_a_folder() -> None:
    a = [sub_item("A", "X1", T0), sub_item("A", "X2", T0 + timedelta(days=1))]
    g = suggest(a, {}, folder=FOLDER)
    assert members(g) == [("a/x1",), ("a/x2",)]
    assert [g.index_in_day(grp) for grp in g.groups] == [1, 1]


def test_flat_folder_unchanged_by_rule0() -> None:
    its = items_at([0, 2, 4, 300, 302])
    descs = {it.base_key: SAME for it in its}
    flat = suggest(its, descs, folder=FOLDER)
    assert members(flat) == [("i000", "i001", "i002"), ("i003", "i004")]


def test_edits_across_folders_are_refused() -> None:
    from laica.core.folders import FolderBoundaryError
    from laica.core.grouping import merge, merge_many, move

    a = [sub_item("A", f"X{i}", T0 + timedelta(seconds=i)) for i in range(2)]
    b = [sub_item("B", f"Y{i}", T0 + timedelta(seconds=i)) for i in range(2)]
    g = suggest(a + b, {}, folder=FOLDER)
    ga, gb = g.group_of("a/x0"), g.group_of("b/y0")
    for edit in (lambda: merge(g, ga, gb), lambda: merge_many(g, [ga, gb]),
                 lambda: move(g, ["a/x0"], gb), lambda: move(g, ["a/x0", "b/y1"], None)):
        with pytest.raises(FolderBoundaryError):
            edit()
    assert move(g, ["a/x1"], None) is not None  # within one folder still fine


def test_names_start_with_the_folder_label() -> None:
    """Feature 012 (contracts/folder-order.md "Group names")."""
    its = [sub_item("", "O1", T0), sub_item("Card10", "A1", T0), sub_item("Card10", "A2", T0 + timedelta(seconds=1)),
           sub_item("Card10/Detail", "D1", T0), sub_item("Card2/Detail", "E1", T0)]
    g = suggest(its, {}, folder=FOLDER)
    names = {grp.members[0]: g.display_name(grp) for grp in g.groups}
    assert names["o1"] == "2026-06-01 09-00-00"  # own photos: no label
    assert names["card10/a1"] == "Card10 - 2026-06-01 09-00 Series 1"
    assert names["card10/detail/d1"].startswith("Card10 › Detail - ")  # "Detail" twice: whole path
    assert names["card2/detail/e1"].startswith("Card2 › Detail - ")
    grp = g.group_of("card10/a1")
    g.content_names[grp.id] = "Wedding cake"
    assert g.display_name(grp) == "Card10 - Wedding cake"
    from dataclasses import replace

    named = Grouping([replace(grp, name="First dance") if x is grp else x for x in g.groups], its)
    assert named.display_name(named.group_of("card10/a1")) == "First dance"
    # A flat folder has no labels at all.
    flat = suggest([sub_item("", "O1", T0)], {}, folder=FOLDER)
    assert flat.display_name(flat.groups[0]) == "2026-06-01 09-00-00"


# -- feature 015: folder separation off ---------------------------------------------------------


def test_folders_not_separated_group_across_folders_without_labels() -> None:
    from laica.core.grouping import merge

    a = [sub_item("100_FUJI", f"A{i}", T0 + timedelta(seconds=i)) for i in range(3)]
    b = [sub_item("101_FUJI", f"B{i}", T0 + timedelta(seconds=3 + i)) for i in range(3)]
    descs = {it.base_key: SAME for it in a + b}
    on = suggest(a + b, descs, folder=FOLDER)
    assert len(on.groups) == 2
    off = suggest(a + b, descs, folder=FOLDER, by_folder=False)
    assert members(off) == [tuple(it.base_key for it in a + b)]
    # Still named after a folder (the first photo's), unless folder names are switched off.
    assert off.display_name(off.groups[0]) == "100_FUJI - 2026-06-01 09-00 Series 1"
    off.folder_names = False
    assert off.display_name(off.groups[0]) == "2026-06-01 09-00 Series 1"
    loose = Grouping(on.groups, a + b, False)  # the same groups, folders not separated
    merged, _ = merge(loose, on.groups[0], on.groups[1])  # allowed now
    assert len(merged.groups) == 1 and not merged.by_folder


def test_turning_separation_on_splits_user_groups_by_folder() -> None:
    a = [sub_item("A", f"X{i}", T0 + timedelta(seconds=i)) for i in range(2)]
    b = [sub_item("B", f"Y{i}", T0 + timedelta(seconds=2 + i)) for i in range(2)]
    user = Group("u1", FOLDER, "Ceremony", GroupOrigin.USER, tuple(it.base_key for it in a + b), T0.date())
    keep = Grouping([user], a + b, by_folder=False)
    split = suggest(a + b, {}, keep=keep, folder=FOLDER)
    parts = sorted(g.members for g in split.groups if g.name == "Ceremony")
    assert parts == [("a/x0", "a/x1"), ("b/y0", "b/y1")]
    assert any(g.id == "u1" for g in split.groups)
