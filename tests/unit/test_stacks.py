"""Camera stacks and covers (feature 004 US2, T026–T027; contracts/stack-rules.md)."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from laica.core import stacks
from laica.core.models import (
    BracketKind,
    CompositeKind,
    Drive,
    ShotInfo,
    Stack,
    StackKind,
    StackOrigin,
)
from laica.core.stacks import Frame, default_cover, recognise

T0 = datetime(2026, 11, 30, 22, 58, 0)
FOLDER = "/photos"


def fr(n: int, t: float, **shot: object) -> Frame:
    """Frame ``dscf<n>`` shot ``t`` seconds after T0 (X-T5, 1/125 s, f/1.8, ISO 2500 by default)."""
    base: dict[str, object] = {"make": "FUJIFILM", "model": "X-T5", "serial": "1", "exposure_time": 1 / 125,
                               "f_number": 1.8, "iso": 2500, "exposure_bias": 1 / 3, "focal_length": 30.0,
                               "drive": Drive.SINGLE}
    base.update(shot)
    return Frame(f"dscf{n:04d}", T0 + timedelta(seconds=t), f"DSCF{n:04d}", ShotInfo(**base))  # type: ignore[arg-type]


def bracket(start: int, t: float, n: int, step: float = 0.2, **varying: list[object]) -> list[Frame]:
    """A camera-marked bracket (Fujifilm style: flag + sequence, kind left open)."""
    out = []
    for i in range(n):
        extra = {k: v[i] for k, v in varying.items()}
        out.append(fr(start + i, t + i * step, drive=Drive.BRACKET, bracket_kind=BracketKind.UNKNOWN,
                      sequence=i + 1, **extra))
    return out


def burst(start: int, t: float, n: int) -> list[Frame]:
    return [fr(start + i, t + i * 0.1, drive=Drive.CONTINUOUS, sequence=i + 1) for i in range(n)]


def kinds(result: list[Stack]) -> list[tuple[StackKind, tuple[str, ...]]]:
    return [(s.kind, s.members) for s in result]


def keys(a: int, b: int) -> tuple[str, ...]:
    return tuple(f"dscf{n:04d}" for n in range(a, b + 1))


# -- rule 2: camera brackets ------------------------------------------------------------------


def test_four_back_to_back_iso_brackets() -> None:
    frames = [f for i in range(4) for f in bracket(10 + 3 * i, 2.0 * i, 3, iso=[2500, 5000, 1250])]
    got = recognise(frames, folder=FOLDER)
    assert kinds(got) == [(StackKind.ISO_BRACKET, keys(10 + 3 * i, 12 + 3 * i)) for i in range(4)]
    assert all(s.origin is StackOrigin.CAMERA for s in got)


@pytest.mark.parametrize(("varying", "kind"), [
    ({"exposure_bias": [1 / 3, 13 / 3, -11 / 3], "exposure_time": [1 / 125, 1 / 8, 1 / 2000]},
     StackKind.EXPOSURE_BRACKET),
    ({"f_number": [1.8, 2.5, 3.5]}, StackKind.APERTURE_BRACKET),
    ({"film_mode": [0, 0x200, 0x120]}, StackKind.FILM_BRACKET),
    ({"dynamic_range": [100, 200, 400]}, StackKind.DR_BRACKET),
    ({"wb_bracket": [767, 767, 767]}, StackKind.WB_BRACKET),
    ({}, StackKind.FOCUS_BRACKET),  # nothing recorded changes (Fujifilm focus bracket)
])
def test_bracket_kind_by_elimination(varying: dict[str, list[object]], kind: StackKind) -> None:
    (s,) = recognise(bracket(1, 0, 3, **varying), folder=FOLDER)
    assert s.kind is kind


def test_known_kind_wins() -> None:
    frames = [fr(1 + i, i * 0.2, drive=Drive.BRACKET, bracket_kind=BracketKind.WB, sequence=i + 1) for i in range(3)]
    assert recognise(frames, folder=FOLDER)[0].kind is StackKind.WB_BRACKET


def test_gap_limits() -> None:
    # An exposure bracket must be quick; a focus bracket may take its time (≤ FOCUS_GAP).
    slow_ae = bracket(1, 0, 3, step=stacks.BRACKET_GAP + 1, iso=[2500, 5000, 1250])
    assert recognise(slow_ae, folder=FOLDER) == []
    slow_focus = bracket(1, 0, 25, step=4.0)
    (s,) = recognise(slow_focus, folder=FOLDER)
    assert s.kind is StackKind.FOCUS_BRACKET and len(s.members) == 25
    too_slow = bracket(1, 0, 3, step=stacks.FOCUS_GAP + 1)
    assert recognise(too_slow, folder=FOLDER) == []


def test_interrupted_bracket_and_missing_sequence() -> None:
    frames = bracket(1, 0, 5, iso=[2500, 5000, 1250, 2500, 5000])
    del frames[2]  # frame 3 deleted: 1, 2, 4, 5 stay one stack
    (s,) = recognise(frames, folder=FOLDER)
    assert s.members == ("dscf0001", "dscf0002", "dscf0004", "dscf0005")
    # Nikon writes no sequence number: a repeated bracket value starts the next bracket.
    nikon = [fr(10 + i, i * 0.3, drive=Drive.BRACKET, bracket_kind=BracketKind.AE, bracket_value=v)
             for i, v in enumerate([0.0, -1.0, 1.0, 0.0, -1.0, 1.0])]
    assert [s.members for s in recognise(nikon, folder=FOLDER)] == [keys(10, 12), keys(13, 15)]


def test_a_single_bracket_frame_is_no_stack() -> None:
    assert recognise(bracket(1, 0, 1), folder=FOLDER) == []


def test_two_bodies_interleaved() -> None:
    a = bracket(1, 0, 3, iso=[2500, 5000, 1250])
    b = [fr(10 + i, 0.05 + i * 0.2, serial="2", drive=Drive.BRACKET, bracket_kind=BracketKind.UNKNOWN,
            sequence=i + 1, iso=[2500, 5000, 1250][i]) for i in range(3)]
    got = recognise(sorted(a + b, key=lambda f: f.time), folder=FOLDER)
    assert sorted(s.members for s in got) == [keys(1, 3), keys(10, 12)]


# -- rule 3: bursts ---------------------------------------------------------------------------


def test_bursts_are_never_stacked() -> None:
    frames = burst(1, 0, 14) + [fr(20 + i, 5 + i * 0.1, drive=Drive.CONTINUOUS, sequence=i + 1,
                                   bracket_kind=BracketKind.NONE) for i in range(16)]
    assert recognise(frames, folder=FOLDER, patterns=False) == []


# -- rules 4, 5: composites -------------------------------------------------------------------


def test_multiple_exposure_takes_its_sources() -> None:
    sources = [fr(9984 + i, i * 5.0) for i in range(4)]
    result = fr(9988, 21, composite=CompositeKind.MULTI, composite_frames=4)
    (s,) = recognise([fr(9980, -100), *sources, result], folder=FOLDER)
    assert s.kind is StackKind.COMPOSITE and s.members == keys(9984, 9988) and s.cover == "dscf9988"


def test_composite_with_fewer_sources_present() -> None:
    sources = [fr(10 + i, i * 5.0) for i in range(2)]
    result = fr(12, 11, composite=CompositeKind.MULTI, composite_frames=4)
    (s,) = recognise([*sources, result], folder=FOLDER)
    assert s.members == keys(10, 12)
    # Sources outside the window, or from another body, are not taken.
    far = [fr(20, 0), fr(21, 400, composite=CompositeKind.MULTI, composite_frames=2)]
    assert recognise(far, folder=FOLDER) == []
    other_body = [fr(30, 0, serial="9"), fr(31, 5, composite=CompositeKind.MULTI, composite_frames=2)]
    assert recognise(other_body, folder=FOLDER) == []


@pytest.mark.parametrize("kind", [CompositeKind.HDR, CompositeKind.PANORAMA, CompositeKind.PIXEL_SHIFT,
                                  CompositeKind.FOCUS_STACK, CompositeKind.GENERAL])
def test_one_file_composites_are_not_stacks(kind: CompositeKind) -> None:
    """mixed 0363–0369: four singles, then in-camera HDRs that saved no sources."""
    frames = [fr(363 + i, i) for i in range(4)] + [fr(367 + i, 12 + 4 * i, composite=kind, composite_frames=3)
                                                   for i in range(3)]
    assert recognise(frames, folder=FOLDER) == []


# -- rules 8, 11: precedence, determinism ------------------------------------------------------


def test_stored_user_stacks_are_kept_and_dismissed_sets_skipped() -> None:
    frames = bracket(1, 0, 3, iso=[2500, 5000, 1250]) + bracket(4, 1, 3, iso=[2500, 5000, 1250])
    user = Stack("u1", FOLDER, StackKind.MIXED, ("dscf0001", "dscf0002"), "dscf0001", StackOrigin.USER)
    got = recognise(frames, folder=FOLDER, stored=[user], dismissed={frozenset(keys(4, 6))})
    assert got == [user]


def test_deterministic_with_stable_ids() -> None:
    frames = bracket(1, 0, 3, iso=[2500, 5000, 1250])
    a = recognise(frames, folder=FOLDER)
    b = recognise(list(frames), folder=FOLDER)
    assert a == b and a[0].id == b[0].id
    # A suggestion the recogniser made before keeps its id (and cover).
    stored = [Stack(a[0].id, FOLDER, a[0].kind, a[0].members, a[0].members[0], StackOrigin.CAMERA)]
    assert recognise(frames, folder=FOLDER, stored=stored)[0].id == a[0].id


# -- rule 9: covers (T027) ------------------------------------------------------------------


def test_exposure_bracket_cover_is_the_median_exposure() -> None:
    """mixed 0400–0408: 0, +4 … +1, −1 … −4 EV; the base frame is shot first."""
    biases = [1 / 3, 13 / 3, 10 / 3, 7 / 3, 4 / 3, -2 / 3, -5 / 3, -8 / 3, -11 / 3]
    times = [1 / 125 * 2 ** (b - 1 / 3) for b in biases]
    frames = bracket(400, 0, 9, exposure_bias=biases, exposure_time=times)
    (s,) = recognise(frames, folder=FOLDER)
    assert s.kind is StackKind.EXPOSURE_BRACKET and s.cover == "dscf0400"


def test_iso_bracket_cover_is_the_base_iso() -> None:
    (s,) = recognise(bracket(409, 0, 3, iso=[2500, 5000, 1250]), folder=FOLDER)
    assert s.cover == "dscf0409"


def test_even_exposure_bracket_takes_the_earlier_of_a_tie() -> None:
    (s,) = recognise(bracket(1, 0, 2, iso=[2500, 5000]), folder=FOLDER)
    assert s.cover == "dscf0001"


def test_other_kinds_use_the_middle_frame() -> None:
    (s,) = recognise(bracket(421, 0, 3, film_mode=[0, 0x200, 0x120]), folder=FOLDER)
    assert s.cover == "dscf0422"
    (f,) = recognise(bracket(1, 0, 4), folder=FOLDER)
    assert f.cover == "dscf0002"  # even: the earlier of the two middle frames


def test_default_cover_without_shots() -> None:
    assert default_cover(StackKind.MIXED, ("a", "b", "c"), {}) == "b"


# -- feature 012: stacks stay within their folder ----------------------------------------------


def test_a_bracket_split_by_a_folder_change_is_no_stack() -> None:
    from dataclasses import replace as dc_replace

    frames = bracket(10, 0.0, 3, iso=[2500, 5000, 1250])
    # The second and third frame are in another folder (same times, same sequence).
    moved = [frames[0]] + [dc_replace(f, key=f"b/{f.key}") for f in frames[1:]]
    got = recognise(moved, folder=FOLDER)
    assert all(len({k.rpartition("/")[0] for k in s.members}) == 1 for s in got)
    assert frames[0].key not in {k for s in got for k in s.members}
    # Within one folder the bracket is found as before.
    inside = [dc_replace(f, key=f"a/{f.key}") for f in frames]
    assert kinds(recognise(inside, folder=FOLDER)) == [(StackKind.ISO_BRACKET, tuple(f"a/{k}" for k in keys(10, 12)))]


def test_a_user_stack_across_folders_is_refused() -> None:
    from laica.core.folders import FolderBoundaryError

    with pytest.raises(FolderBoundaryError):
        stacks.create(["a/x", "b/y"], [], ["a/x", "b/y"], folder=FOLDER)
    assert stacks.create(["a/x", "a/y"], [], ["a/x", "a/y"], folder=FOLDER).after


def test_folders_not_separated_stack_across_folders() -> None:
    from dataclasses import replace as dc_replace

    frames = bracket(10, 0.0, 3, iso=[2500, 5000, 1250])
    moved = [frames[0]] + [dc_replace(f, key=f"b/{f.key}") for f in frames[1:]]
    got = recognise(moved, folder=FOLDER, by_folder=False)
    assert [len(s.members) for s in got] == [3]
    assert stacks.create(["a/x", "b/y"], [], ["a/x", "b/y"], folder=FOLDER, by_folder=False).after
