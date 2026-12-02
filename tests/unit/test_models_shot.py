"""Feature 004 model types (T005): ShotInfo, Stack, StackChange (data-model.md)."""

from __future__ import annotations

import pytest

from laica.core.models import (
    STACK_CHANGE_LABELS,
    BracketKind,
    CompositeKind,
    Drive,
    ShotInfo,
    Stack,
    StackChange,
    StackKind,
    StackOrigin,
)


def _shot() -> ShotInfo:
    return ShotInfo(make="FUJIFILM", model="X-T5", serial="1", exposure_time=1 / 125, f_number=1.8,
                    iso=2500, exposure_bias=1 / 3, focal_length=30.0, drive=Drive.BRACKET, sequence=2,
                    bracket_kind=BracketKind.WB, composite=CompositeKind.NONE, film_mode=0x200,
                    wb_bracket=767, dynamic_range=100, evidence=("Fujifilm AutoBracketing = 1",),
                    signature="a.jpg:1:2", reader_version=1)


def test_shot_round_trips_through_a_dict() -> None:
    shot = _shot()
    assert ShotInfo.from_dict(shot.to_dict()) == shot
    # Unknown keys (a newer reader) are ignored; enums come back from their string values.
    data = {**shot.to_dict(), "future_field": 1, "drive": "CONTINUOUS"}
    again = ShotInfo.from_dict(data)
    assert again.drive is Drive.CONTINUOUS and again.evidence == shot.evidence


def test_enum_values_are_stable_strings() -> None:
    assert Drive("BRACKET") is Drive.BRACKET
    assert BracketKind("FOCUS") is BracketKind.FOCUS
    assert CompositeKind("HDR") is CompositeKind.HDR
    assert StackKind("PANORAMA") is StackKind.PANORAMA
    assert [o.value for o in StackOrigin] == ["CAMERA", "SUGGESTED", "CONFIRMED", "USER"]


def test_exposure_value_includes_iso() -> None:
    a = ShotInfo(exposure_time=1 / 100, f_number=2.0, iso=100)
    b = ShotInfo(exposure_time=1 / 100, f_number=2.0, iso=200)
    assert a.exposure_value is not None and b.exposure_value is not None
    assert b.exposure_value - a.exposure_value == pytest.approx(1.0)
    assert ShotInfo().exposure_value is None


def test_stack_invariants() -> None:
    s = Stack("s1", "/f", StackKind.EXPOSURE_BRACKET, ("a", "b", "c"), "a", StackOrigin.CAMERA)
    assert s.kind is StackKind.EXPOSURE_BRACKET and not s.is_suggestion
    with pytest.raises(ValueError, match="two members"):
        Stack("s", "/f", StackKind.MIXED, ("a",), "a", StackOrigin.USER)
    with pytest.raises(ValueError, match="duplicate"):
        Stack("s", "/f", StackKind.MIXED, ("a", "a"), "a", StackOrigin.USER)
    with pytest.raises(ValueError, match="cover"):
        Stack("s", "/f", StackKind.MIXED, ("a", "b"), "c", StackOrigin.USER)
    assert Stack("s", "/f", "PANORAMA", ("a", "b"), "b", "SUGGESTED").is_suggestion  # type: ignore[arg-type]


def test_stack_change_keys_and_labels() -> None:
    before = Stack("s1", "/f", StackKind.FOCUS_BRACKET, ("a", "b", "c"), "b", StackOrigin.CAMERA)
    after = Stack("s1", "/f", StackKind.FOCUS_BRACKET, ("a", "b"), "b", StackOrigin.USER)
    ch = StackChange((before,), (after,), "Take out of stack")
    assert ch.item_keys == ("a", "b", "c")
    assert ch.label in STACK_CHANGE_LABELS
