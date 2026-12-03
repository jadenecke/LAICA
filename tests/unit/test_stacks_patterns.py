"""Suggested stacks from patterns (feature 004 US3, T046; contracts/stack-rules.md rules 6–8)."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from laica.core import stacks
from laica.core.models import BracketKind, Drive, PanoPair, ShotInfo, StackKind, StackOrigin
from laica.core.similarity import Descriptor, compute_descriptor
from laica.core.stacks import Frame, pano_pairs_needed, recognise
from tests.helpers import scenes

T0 = datetime(2026, 11, 30, 23, 38, 53)
F = "/photos"


def fr(n: int, t: float, **shot: object) -> Frame:
    base: dict[str, object] = {"make": "FUJIFILM", "model": "X-T5", "serial": "1", "exposure_time": 1 / 125,
                               "f_number": 1.8, "iso": 2500, "exposure_bias": 0.0, "focal_length": 30.0,
                               "drive": Drive.SINGLE}
    base.update(shot)
    return Frame(f"k{n:03d}", T0 + timedelta(seconds=t), f"K{n:03d}", ShotInfo(**base))  # type: ignore[arg-type]


def pairs(frames: list[Frame], steps: list[tuple[float, float]], peak: float = 0.3) -> dict[tuple[str, str], PanoPair]:
    out = {}
    for (a, b), (dx, dy) in zip(zip(frames, frames[1:], strict=False), steps, strict=True):
        out[(a.key, b.key)] = PanoPair(a.key, b.key, "", "", dx, dy, peak)
    return out


# -- panoramas --------------------------------------------------------------------------------


def test_many_small_steps_make_a_panorama_also_in_continuous_drive() -> None:
    """Like mixed 0554–0584: a hand-held pan shot as a CL burst, small overlapping steps."""
    frames = [fr(i, i * 0.4, drive=Drive.CONTINUOUS, sequence=i + 1) for i in range(31)]
    steps = [(-0.13, 0.002)] * 30
    steps[0] = (-0.004, 0.0)  # nearly no movement at the start
    (s,) = recognise(frames, folder=F, pano_pairs=pairs(frames, steps))
    assert s.kind is StackKind.PANORAMA and s.origin is StackOrigin.SUGGESTED
    assert s.members == tuple(f.key for f in frames) and s.cover == frames[15].key


def test_needed_pairs_are_the_neighbours_of_candidate_runs() -> None:
    frames = [fr(i, i * 0.4, drive=Drive.CONTINUOUS) for i in range(4)] + [fr(9, 500)]
    assert pano_pairs_needed(frames, []) == [("k000", "k001"), ("k001", "k002"), ("k002", "k003")]


def test_static_bursts_and_focus_brackets_are_no_panorama() -> None:
    frames = [fr(i, i * 0.1, drive=Drive.CONTINUOUS) for i in range(14)]
    assert recognise(frames, folder=F, pano_pairs=pairs(frames, [(0.004, -0.002)] * 13)) == []
    # A slight drift over a long focus bracket stays below the span.
    focus = [fr(i, i * 2.0, drive=Drive.BRACKET, bracket_kind=BracketKind.UNKNOWN, sequence=i + 1) for i in range(25)]
    got = recognise(focus, folder=F, pano_pairs=pairs(focus, [(0.0, -0.014)] * 24))
    assert [s.kind for s in got] == [StackKind.FOCUS_BRACKET]


def test_mixed_directions_and_big_jumps_are_no_panorama() -> None:
    frames = [fr(i, i * 1.0) for i in range(6)]
    zigzag = [(0.3, 0.0), (-0.3, 0.0)] * 2 + [(0.3, 0.0)]
    assert recognise(frames, folder=F, pano_pairs=pairs(frames, zigzag)) == []
    jumps = [(0.9, 0.0)] * 5  # no overlap: not one panorama
    assert recognise(frames, folder=F, pano_pairs=pairs(frames, jumps)) == []
    sideways = [(0.3, 0.2)] * 5  # wandering across the pan axis
    assert recognise(frames, folder=F, pano_pairs=pairs(frames, sideways)) == []


def test_missing_pairs_wait_and_uncertain_steps() -> None:
    frames = [fr(i, i * 1.0) for i in range(5)]
    assert recognise(frames, folder=F, pano_pairs={}) == []
    weak = pairs(frames, [(0.3, 0.0)] * 4, peak=0.0)
    assert recognise(frames, folder=F, pano_pairs=weak) == []
    # mixed 0578→0579: one dark pair with a weak peak and a wild shift inside a clear pan.
    pan = [fr(i, i * 0.5) for i in range(9)]
    pp = pairs(pan, [(-0.2, 0.0)] * 8)
    pp[("k004", "k005")] = PanoPair("k004", "k005", "", "", 0.01, 0.16, 0.027)
    (s,) = recognise(pan, folder=F, pano_pairs=pp)
    assert s.kind is StackKind.PANORAMA and len(s.members) == 9
    # Too many uncertain steps: no suggestion.
    unsure = pairs(pan, [(-0.2, 0.0)] * 8, peak=0.05)
    assert recognise(pan, folder=F, pano_pairs=unsure) == []


def test_panorama_needs_one_body_and_focal_length() -> None:
    frames = [fr(i, i * 1.0, focal_length=30.0 if i < 2 else 50.0) for i in range(4)]
    assert recognise(frames, folder=F, pano_pairs=pairs(frames, [(0.3, 0.0)] * 3)) == []


def test_dismissed_panorama_is_not_suggested_again() -> None:
    frames = [fr(i, i * 1.0) for i in range(4)]
    pp = pairs(frames, [(0.3, 0.0)] * 3)
    (s,) = recognise(frames, folder=F, pano_pairs=pp)
    assert recognise(frames, folder=F, pano_pairs=pp, dismissed={frozenset(s.members)}) == []


# -- unmarked brackets --------------------------------------------------------------------------


def _descs(n: int) -> dict[str, Descriptor | None]:
    base = scenes.scene("forest", 4)
    return {f"k{i:03d}": compute_descriptor(base) for i in range(n)}


def test_unmarked_exposure_bracket() -> None:
    biases = [0.0, -1.0, 1.0]
    frames = [fr(i, i * 0.5, exposure_bias=b, exposure_time=1 / 125 * 2 ** b) for i, b in enumerate(biases)]
    (s,) = recognise(frames, folder=F, descriptors=_descs(3))
    assert s.kind is StackKind.EXPOSURE_BRACKET and s.origin is StackOrigin.SUGGESTED and s.cover == "k000"


def test_unmarked_iso_bracket() -> None:
    frames = [fr(i, i * 0.5, iso=iso) for i, iso in enumerate([800, 1600, 3200])]
    (s,) = recognise(frames, folder=F, descriptors=_descs(3))
    assert s.kind is StackKind.ISO_BRACKET and s.cover == "k001"


def test_irregular_or_unanalysed_exposures_are_no_bracket() -> None:
    times = [1 / 125, 1 / 100, 1 / 160]  # auto exposure wobbling by a third of a stop
    wobble = [fr(i, i * 0.5, exposure_time=t) for i, t in enumerate(times)]
    assert recognise(wobble, folder=F, descriptors=_descs(3)) == []
    biases = [0.0, -1.0, 1.0]
    frames = [fr(i, i * 0.5, exposure_bias=b, exposure_time=1 / 125 * 2 ** b) for i, b in enumerate(biases)]
    assert recognise(frames, folder=F, descriptors={}) == []  # framing not known yet: wait


def test_bursts_are_never_brackets_and_framing_must_match() -> None:
    biases = [0.0, -1.0, 1.0]
    burst = [fr(i, i * 0.1, drive=Drive.CONTINUOUS, exposure_bias=b, exposure_time=1 / 125 * 2 ** b)
             for i, b in enumerate(biases)]
    assert recognise(burst, folder=F, descriptors=_descs(3), pano_pairs={}) == []
    frames = [fr(i, i * 0.5, exposure_bias=b, exposure_time=1 / 125 * 2 ** b) for i, b in enumerate(biases)]
    different = {f"k{i:03d}": compute_descriptor(scenes.scene(kind, i))
                 for i, kind in enumerate(["forest", "water", "person"])}
    assert recognise(frames, folder=F, descriptors=different) == []


def test_unmarked_focus_bracket() -> None:
    frames = [fr(i, i * 1.5, focus_distance=d) for i, d in enumerate([0.5, 0.6, 0.7, 0.8])]
    (s,) = recognise(frames, folder=F, descriptors=_descs(4))
    assert s.kind is StackKind.FOCUS_BRACKET and s.origin is StackOrigin.SUGGESTED


def test_constants_are_versioned() -> None:
    assert stacks.STACKS_VERSION >= 1 and 0 < stacks.PANO_SPAN <= 1.5


# -- multi-row panoramas (serpentine: left → right, down, right → left) -----------------------


def _serpentine(rows: int, per_row: int, step: float = -0.25, down: float = 0.45,
                first_dir: int = 1) -> tuple[list[Frame], dict[tuple[str, str], PanoPair]]:
    """Steps as phase correlation reports them: the content moves against the camera."""
    frames = [fr(i, i * 0.6, drive=Drive.CONTINUOUS) for i in range(rows * per_row)]
    steps: list[tuple[float, float]] = []
    direction = first_dir
    for r in range(rows):
        steps.extend([(step * direction, 0.003)] * (per_row - 1))
        if r < rows - 1:
            steps.append((0.02, -down))  # tilt to the next row
            direction = -direction
    return frames, pairs(frames, steps)


def test_two_row_serpentine_is_one_panorama() -> None:
    frames, pp = _serpentine(2, 6)
    (s,) = recognise(frames, folder=F, pano_pairs=pp)
    assert s.kind is StackKind.PANORAMA and s.members == tuple(f.key for f in frames)


def test_three_rows_and_reverse_order() -> None:
    frames, pp = _serpentine(3, 5, first_dir=-1)
    (s,) = recognise(frames, folder=F, pano_pairs=pp)
    assert len(s.members) == 15


def test_rows_with_an_uncertain_step_inside() -> None:
    frames, pp = _serpentine(2, 6)
    pp[("k002", "k003")] = PanoPair("k002", "k003", "", "", 0.1, 0.3, 0.02)  # dark pair
    (s,) = recognise(frames, folder=F, pano_pairs=pp)
    assert len(s.members) == 12


def test_back_and_forth_in_one_row_is_not_joined() -> None:
    """Panning back over the same strip without moving to another row: no two-row panorama."""
    frames, pp = _serpentine(2, 6, down=0.0)
    got = recognise(frames, folder=F, pano_pairs=pp)
    assert got and all(len(s.members) < 12 for s in got)  # each direction on its own at most


def test_rows_that_do_not_overlap_are_not_joined() -> None:
    """Two rows that cover different stretches (moved on after the tilt) stay separate."""
    frames = [fr(i, i * 0.6, drive=Drive.CONTINUOUS) for i in range(12)]
    steps = [(-0.25, 0.0)] * 5 + [(-1.5 * 0.5, -0.45)] + [(-0.25, 0.0)] * 5  # same direction, far on
    pp = pairs(frames, steps)
    got = recognise(frames, folder=F, pano_pairs=pp)
    assert all(len(s.members) <= 6 for s in got)


def test_two_panoramas_a_minute_apart_stay_two() -> None:
    a = [fr(i, i * 0.6) for i in range(6)]
    b = [fr(10 + i, 60 + i * 0.6) for i in range(6)]
    pp = {**pairs(a, [(-0.25, 0.0)] * 5), **pairs(b, [(0.25, 0.0)] * 5)}
    got = recognise(a + b, folder=F, pano_pairs=pp)
    assert [len(s.members) for s in got] == [6, 6]


@pytest.mark.parametrize(("row_gap", "joined"), [(80, True), (150, False)])
def test_two_row_panorama_from_real_measurements(row_gap: int, joined: bool) -> None:
    """Crops of one wide scene in a serpentine, measured by phase correlation (not given steps).
    Rows overlapping by half (80 of 160 px) are joined; rows that barely overlap (10 px) cannot be
    measured at the tilt, so they stay separate rows."""
    import numpy as np
    from PIL import Image, ImageFilter

    from laica.core.panorama import measure_shift, to_grey

    rng = np.random.default_rng(11)
    canvas = Image.fromarray(rng.integers(0, 255, (330, 900, 3), dtype=np.uint8), "RGB").filter(
        ImageFilter.GaussianBlur(3))
    w, h, step = 240, 160, 70
    xs = [i * step for i in range(7)]
    spots = [(x, 0) for x in xs] + [(x, row_gap) for x in reversed(xs)]  # row 1 → right, tilt, row 2 ← left
    crops = [to_grey(canvas.crop((x, y, x + w, y + h))) for x, y in spots]
    frames = [fr(i, i * 0.5, drive=Drive.CONTINUOUS) for i in range(len(spots))]
    pp = {}
    for (a, b), (ga, gb) in zip(zip(frames, frames[1:], strict=False), zip(crops, crops[1:], strict=False),
                                strict=True):
        s = measure_shift(ga, gb)
        pp[(a.key, b.key)] = PanoPair(a.key, b.key, "", "", s.dx, s.dy, s.peak)
    got = recognise(frames, folder=F, pano_pairs=pp)
    sizes = [len(st.members) for st in got]
    assert sizes == [14] if joined else (len(sizes) == 2 and sum(sizes) == 14)
