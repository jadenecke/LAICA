"""Stacks: frames that belong together (feature 004, contracts/stack-rules.md, research T4–T6).

``recognise`` forms stacks from what the cameras recorded (brackets, a multiple exposure with
its sources) and — with ``patterns`` — suggests hand-held panoramas and unmarked brackets from
settings and image content. Stacks the user confirmed or made are kept as they are; dissolved
member sets are never suggested again. The edits (``confirm`` … ``set_cover``) return
``StackChange``s for the shared undo history.

Pure Python, deterministic: the same inputs give the same stacks with the same ids.
"""

from __future__ import annotations

import hashlib
import math
import statistics
import uuid
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime

from laica.core.folders import FolderBoundaryError, subfolder_of
from laica.core.models import (
    BracketKind,
    CompositeKind,
    Drive,
    PanoPair,
    ShotInfo,
    Stack,
    StackChange,
    StackKind,
    StackOrigin,
)
from laica.core.similarity import Descriptor

STACKS_VERSION = 1

# Constants (contracts/stack-rules.md, version 1). Provisional until calibrated on samples.
BRACKET_GAP = 2.0  # s between frames of an exposure / ISO / WB / … bracket
FOCUS_GAP = 30.0  # s between frames of a focus bracket (or a bracket of unknown kind)
PANO_GAP = 30.0  # s between panorama frames
COMPOSITE_WINDOW = 300.0  # s: the sources of a separate composite lie within this before it
MIN_STEP_EV = 1 / 3
PATTERN_MIN_STEP_EV = 2 / 3  # unmarked brackets: stricter, so auto-exposure wobble never qualifies
PATTERN_MAX_FRAMES = 9
SAME_FRAMING = 0.80
SAME_FRAMING_FOCUS = 0.90
PANO_STEP_MAX = 0.75
PANO_CROSS = 0.10
PANO_SPAN = 0.80
PANO_DIRECTION = 0.80
PANO_PEAK = 0.08  # a step with a weaker correlation peak is uncertain (dark or plain frames)
PANO_UNCERTAIN = 0.25  # share of uncertain steps a panorama may have; they neither count nor fail
PANO_MIN_FRAMES = 3
PANO_ROW_TURN = 0.05  # a step this far back along the pan axis starts a new row
PANO_ROW_OVERLAP = 0.5  # neighbouring rows must cover at least this share of the same stretch

_KIND_OF = {
    BracketKind.AE: StackKind.EXPOSURE_BRACKET, BracketKind.ISO: StackKind.ISO_BRACKET,
    BracketKind.WB: StackKind.WB_BRACKET, BracketKind.FILM: StackKind.FILM_BRACKET,
    BracketKind.DR: StackKind.DR_BRACKET, BracketKind.FLASH: StackKind.FLASH_BRACKET,
    BracketKind.APERTURE: StackKind.APERTURE_BRACKET, BracketKind.FOCUS: StackKind.FOCUS_BRACKET,
    BracketKind.PANORAMA: StackKind.PANORAMA, BracketKind.PIXEL_SHIFT: StackKind.PIXEL_SHIFT,
}
_QUICK_KINDS = {BracketKind.AE, BracketKind.ISO, BracketKind.WB, BracketKind.FILM, BracketKind.DR,
                BracketKind.FLASH, BracketKind.APERTURE}
_EXPOSURE_KINDS = {StackKind.EXPOSURE_BRACKET, StackKind.ISO_BRACKET, StackKind.APERTURE_BRACKET}
# Composites whose camera also saves the source frames as separate files (rule 4); the others
# (HDR, in-camera panorama, pixel shift, focus / low-light stacks) are one file (rule 5).
_SEPARATE_SOURCES = {CompositeKind.MULTI}


@dataclass(frozen=True)
class Frame:
    """One item as recognition sees it, in gallery (capture-time) order."""

    key: str
    time: datetime | None
    name: str
    shot: ShotInfo | None


# --------------------------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------------------------


def _seconds(a: Frame, b: Frame) -> float | None:
    if a.time is None or b.time is None:
        return None
    ta, tb = a.time, b.time
    if (ta.tzinfo is None) != (tb.tzinfo is None):
        ta, tb = ta.replace(tzinfo=None), tb.replace(tzinfo=None)
    return abs((tb - ta).total_seconds())


def _body(f: Frame) -> tuple[str, str, str]:
    return f.shot.body if f.shot is not None else ("", "", "")


def stack_id(folder: str, members: Iterable[str]) -> str:
    """Deterministic id of a recognised stack: stable while its member set is unchanged."""
    digest = hashlib.sha1("\x1f".join([folder, *sorted(members)]).encode(), usedforsecurity=False)
    return digest.hexdigest()[:32]


def _differs(values: Sequence[float | int | None], tolerance: float = 0.0) -> bool:
    known = [v for v in values if v is not None]
    return len(known) >= 2 and max(known) - min(known) > tolerance


def _log2_spread(values: Sequence[float | int | None]) -> float:
    known = [math.log2(v) for v in values if v is not None and v > 0]
    return max(known) - min(known) if len(known) >= 2 else 0.0


def bracket_kind(shots: Sequence[ShotInfo]) -> StackKind:
    """A camera bracket's kind: the camera's own if it said, else what changes between frames."""
    known = {s.bracket_kind for s in shots} - {BracketKind.UNKNOWN, BracketKind.NONE}
    if len(known) == 1:
        return _KIND_OF[known.pop()]
    if any(s.wb_bracket for s in shots):
        return StackKind.WB_BRACKET
    step = MIN_STEP_EV - 0.01
    if _log2_spread([s.iso for s in shots]) >= step:
        return StackKind.ISO_BRACKET
    time_spread = _log2_spread([s.exposure_time for s in shots])
    bias_changes = _differs([s.exposure_bias for s in shots], step)
    if time_spread >= step or bias_changes:
        return StackKind.EXPOSURE_BRACKET
    if 2 * _log2_spread([s.f_number for s in shots]) >= step:
        return StackKind.APERTURE_BRACKET
    if _differs([s.film_mode for s in shots]):
        return StackKind.FILM_BRACKET
    if _differs([s.dynamic_range for s in shots]):
        return StackKind.DR_BRACKET
    return StackKind.FOCUS_BRACKET


def default_cover(kind: StackKind, members: Sequence[str], shots: Mapping[str, ShotInfo | None],
                  result: str | None = None) -> str:
    """Rule 9: the result of a composite; the median-exposure frame of an exposure / ISO bracket
    (earliest on a tie); the middle frame (the earlier of two) otherwise."""
    if result is not None and result in members:
        return result
    if kind in _EXPOSURE_KINDS:
        evs = [(i, s.exposure_value) for i, k in enumerate(members)
               if (s := shots.get(k)) is not None and s.exposure_value is not None]
        if len(evs) == len(members) and evs:
            target = statistics.median(v for _i, v in evs)
            best = min(evs, key=lambda iv: (abs(iv[1] - target), iv[0]))
            return members[best[0]]
    return members[(len(members) - 1) // 2]


# --------------------------------------------------------------------------------------------
# Recognition
# --------------------------------------------------------------------------------------------


def _camera_brackets(frames: Sequence[Frame]) -> list[list[Frame]]:
    """Rule 2: runs of camera-marked bracket frames, per body, in shooting order."""
    runs: list[list[Frame]] = []
    current: dict[tuple[str, str, str], list[Frame]] = {}
    last_of_body: dict[tuple[str, str, str], Frame] = {}

    def close(body: tuple[str, str, str]) -> None:
        run = current.pop(body, None)
        if run is not None and len(run) >= 2:
            runs.append(run)

    for f in frames:
        body = _body(f)
        prev = last_of_body.get(body)
        last_of_body[body] = f
        s = f.shot
        if s is None or s.drive is not Drive.BRACKET or s.composite is not CompositeKind.NONE:
            close(body)
            continue
        run = current.get(body)
        if run is not None and prev is not run[-1]:
            close(body)  # another photo of this body came in between
            run = None
        if run is not None:
            last = run[-1].shot
            assert last is not None
            kind = s.bracket_kind
            limit = _quick_gap(run[-1]) if kind in _QUICK_KINDS else FOCUS_GAP
            gap = _seconds(run[-1], f)
            new = gap is None or gap > limit
            if s.sequence is not None and last.sequence is not None:
                new = new or s.sequence <= last.sequence
            elif s.sequence is None and s.bracket_value is not None:
                new = new or any(o.shot is not None and o.shot.bracket_value == s.bracket_value for o in run)
            if kind is not BracketKind.UNKNOWN and last.bracket_kind is not BracketKind.UNKNOWN:
                new = new or kind is not last.bracket_kind
            if new:
                close(body)
                run = None
        if run is None:
            current[body] = [f]
        else:
            run.append(f)
    for body in list(current):
        close(body)
    return runs


_QUICK_STACKS = {StackKind.EXPOSURE_BRACKET, StackKind.ISO_BRACKET, StackKind.WB_BRACKET,
                 StackKind.FILM_BRACKET, StackKind.DR_BRACKET, StackKind.FLASH_BRACKET,
                 StackKind.APERTURE_BRACKET}


def _quick_gap(prev: Frame) -> float:
    """Longest pause after ``prev`` inside a quick bracket: BRACKET_GAP plus its exposure time."""
    t = prev.shot.exposure_time if prev.shot is not None else None
    return BRACKET_GAP + (t or 0.0)


def _split_quick(run: list[Frame]) -> list[list[Frame]]:
    """A run whose kind turns out to be a quick bracket (exposure, ISO, film, …) is split at
    pauses longer than such a bracket takes; pieces of one frame are dropped."""
    shots = [f.shot for f in run if f.shot is not None]
    if bracket_kind(shots) not in _QUICK_STACKS:
        return [run]
    pieces: list[list[Frame]] = [[run[0]]]
    for prev, f in zip(run, run[1:], strict=False):
        gap = _seconds(prev, f)
        if gap is None or gap > _quick_gap(prev):
            pieces.append([f])
        else:
            pieces[-1].append(f)
    return [p for p in pieces if len(p) >= 2]


def _separate_composites(frames: Sequence[Frame], taken: set[str]) -> list[tuple[list[Frame], Frame]]:
    """Rule 4: a result whose camera saved the sources as files, plus those sources."""
    out: list[tuple[list[Frame], Frame]] = []
    for i, f in enumerate(frames):
        s = f.shot
        if s is None or s.composite not in _SEPARATE_SOURCES or not s.composite_frames or s.composite_frames < 2:
            continue
        if f.key in taken:
            continue
        sources: list[Frame] = []
        for prev in reversed(frames[:i]):
            if len(sources) >= s.composite_frames:
                break
            if _body(prev) != _body(f):
                continue
            ps = prev.shot
            gap = _seconds(prev, f)
            if (ps is None or prev.key in taken or ps.composite is not CompositeKind.NONE
                    or ps.drive is Drive.BRACKET or gap is None or gap > COMPOSITE_WINDOW
                    or (ps.focal_length and s.focal_length and abs(ps.focal_length - s.focal_length) > 0.5)):
                break
            sources.insert(0, prev)
        if sources:
            out.append((sources, f))
    return out


def _make(folder: str, kind: StackKind, members: Sequence[Frame], origin: StackOrigin,
          stored_by_set: Mapping[frozenset[str], Stack], result: str | None = None) -> Stack:
    keys = tuple(f.key for f in members)
    old = stored_by_set.get(frozenset(keys))
    shots = {f.key: f.shot for f in members}
    cover = old.cover if old is not None and old.cover in keys else default_cover(kind, keys, shots, result)
    sid = old.id if old is not None else stack_id(folder, keys)
    return Stack(sid, folder, kind, keys, cover, origin)


def recognise(
    frames: Sequence[Frame], *, folder: str, stored: Sequence[Stack] = (),
    dismissed: Iterable[frozenset[str]] = (), patterns: bool = True,
    descriptors: Mapping[str, object] | None = None, pano_pairs: Mapping[tuple[str, str], PanoPair] | None = None,
    by_folder: bool = True,
) -> list[Stack]:
    """All stacks of a folder (rules 1–11). ``frames`` in gallery order (capture time, name).

    ``stored`` are the folder's current stacks: CONFIRMED / USER ones are kept unchanged and
    their frames are not stacked again; CAMERA / SUGGESTED ones only lend their ids and covers.
    Feature 012: recognition runs per subfolder, so no stack spans two folders.
    """
    if not by_folder:  # feature 015: folders not separated, the whole tree is one folder
        return _recognise_folder(frames, folder=folder, stored=stored, dismissed=dismissed, patterns=patterns,
                                 descriptors=descriptors, pano_pairs=pano_pairs)
    parts: dict[str, list[Frame]] = {}
    for f in frames:
        parts.setdefault(subfolder_of(f.key), []).append(f)
    if len(parts) <= 1:
        return _recognise_folder(frames, folder=folder, stored=stored, dismissed=dismissed, patterns=patterns,
                                 descriptors=descriptors, pano_pairs=pano_pairs)
    result: list[Stack] = []
    for sub, part in parts.items():
        mine = [s for s in stored if s.members and subfolder_of(s.members[0]) == sub]
        result.extend(_recognise_folder(part, folder=folder, stored=mine, dismissed=dismissed, patterns=patterns,
                                        descriptors=descriptors, pano_pairs=pano_pairs))
    # Kept stacks whose frames are not shown (e.g. a subfolder left out) stay as they are.
    shown = set(parts)
    result.extend(s for s in stored if s.is_kept_by_recognition and s.members
                  and subfolder_of(s.members[0]) not in shown)
    return result


def _recognise_folder(
    frames: Sequence[Frame], *, folder: str, stored: Sequence[Stack] = (),
    dismissed: Iterable[frozenset[str]] = (), patterns: bool = True,
    descriptors: Mapping[str, object] | None = None, pano_pairs: Mapping[tuple[str, str], PanoPair] | None = None,
) -> list[Stack]:
    """``recognise`` for the frames of one folder."""
    dismissed = set(dismissed)
    kept = [s for s in stored if s.is_kept_by_recognition]
    taken = {k for s in kept for k in s.members}
    stored_by_set = {frozenset(s.members): s for s in stored if not s.is_kept_by_recognition}
    free = [f for f in frames if f.key not in taken]
    result: list[Stack] = list(kept)

    def add(stack: Stack) -> None:
        if frozenset(stack.members) in dismissed or taken.intersection(stack.members):
            return
        taken.update(stack.members)
        result.append(stack)

    for run in _camera_brackets(free):
        for piece in _split_quick(run):
            shots = [f.shot for f in piece if f.shot is not None]
            add(_make(folder, bracket_kind(shots), piece, StackOrigin.CAMERA, stored_by_set))
    for sources, res in _separate_composites(free, taken):
        add(_make(folder, StackKind.COMPOSITE, [*sources, res], StackOrigin.CAMERA, stored_by_set, res.key))
    if patterns:
        rest = [f for f in free if f.key not in taken]
        for kind, run in suggest_patterns(rest, descriptors or {}, pano_pairs or {}):
            add(_make(folder, kind, run, StackOrigin.SUGGESTED, stored_by_set))
    order = {f.key: i for i, f in enumerate(frames)}
    result.sort(key=lambda s: min(order.get(k, len(order)) for k in s.members))
    return result


def _ev_close(a: ShotInfo | None, b: ShotInfo | None, limit: float) -> bool:
    ea = a.exposure_value if a is not None else None
    eb = b.exposure_value if b is not None else None
    return ea is None or eb is None or abs(ea - eb) <= limit


def _same_lens(a: ShotInfo | None, b: ShotInfo | None) -> bool:
    fa = a.focal_length if a is not None else None
    fb = b.focal_length if b is not None else None
    return fa is None or fb is None or abs(fa - fb) <= 0.5


def _runs(frames: Sequence[Frame], joins: Callable[[Frame, Frame], bool]) -> list[list[Frame]]:
    """Maximal runs of consecutive frames of one body where ``joins(prev, frame)`` holds."""
    runs: list[list[Frame]] = []
    open_runs: dict[tuple[str, str, str], list[Frame]] = {}
    for f in frames:
        body = _body(f)
        run = open_runs.get(body)
        if run is not None and joins(run[-1], f):
            run.append(f)
            continue
        if run is not None:
            runs.append(run)
        open_runs[body] = [f]
    runs.extend(open_runs.values())
    return runs


def _pano_candidate(f: Frame) -> bool:
    s = f.shot
    return s is not None and s.composite is CompositeKind.NONE and s.drive is not Drive.BRACKET


def _pano_runs(frames: Sequence[Frame]) -> list[list[Frame]]:
    def joins(prev: Frame, f: Frame) -> bool:
        gap = _seconds(prev, f)
        return (gap is not None and gap <= PANO_GAP and _same_lens(prev.shot, f.shot)
                and _ev_close(prev.shot, f.shot, MIN_STEP_EV + 0.01))

    runs = _runs([f for f in frames if _pano_candidate(f)], joins)
    return [r for r in runs if len(r) >= PANO_MIN_FRAMES]


def pano_pairs_needed(frames: Sequence[Frame], stacks: Sequence[Stack]) -> list[tuple[str, str]]:
    """Neighbouring photos whose shift the panorama rule needs (outside camera / kept stacks)."""
    taken = {k for st in stacks if st.origin is not StackOrigin.SUGGESTED for k in st.members}
    free = [f for f in frames if f.key not in taken]
    return [(a.key, b.key) for run in _pano_runs(free) for a, b in zip(run, run[1:], strict=False)]


def _pano_piece(run: list[Frame], all_steps: list[tuple[float, float] | None]) -> bool:
    """``all_steps``: the shift of each step, ``None`` for an uncertain step."""
    if len(run) < PANO_MIN_FRAMES or not all_steps:
        return False
    steps = [d for d in all_steps if d is not None]
    if len(steps) < max(1, (1 - PANO_UNCERTAIN) * len(all_steps)):
        return False
    sx, sy = sum(d[0] for d in steps), sum(d[1] for d in steps)
    axis = 0 if abs(sx) >= abs(sy) else 1
    span = sx if axis == 0 else sy
    if abs(span) < PANO_SPAN:
        return False
    if any(abs(d[1 - axis]) > PANO_CROSS for d in steps):
        return False
    moving = [d[axis] for d in steps if abs(d[axis]) >= 0.01]
    same = sum(1 for v in moving if (v > 0) == (span > 0))
    return bool(moving) and same / len(moving) >= PANO_DIRECTION


Step = tuple[float, float] | None


def _rows(frames: list[Frame], steps: list[Step]) -> tuple[int, list[tuple[list[Frame], list[Step]]], list[Step]]:
    """Split a run into rows: a new row starts where the camera tilts (a step clearly across the
    pan axis) or turns back along it. Returns the pan axis, the rows and the steps between them."""
    certain = [d for d in steps if d is not None]
    axis = 0 if sum(abs(d[0]) for d in certain) >= sum(abs(d[1]) for d in certain) else 1
    rows: list[tuple[list[Frame], list[Step]]] = []
    between: list[Step] = []
    cur_f: list[Frame] = [frames[0]]
    cur_s: list[Step] = []
    sign = 0
    for f, d in zip(frames[1:], steps, strict=True):
        turn = False
        if d is not None:
            along, cross = d[axis], d[1 - axis]
            turn = abs(cross) > PANO_CROSS or (sign != 0 and abs(along) >= PANO_ROW_TURN and (along > 0) != (sign > 0))
        if turn:
            rows.append((cur_f, cur_s))
            between.append(d)
            cur_f, cur_s, sign = [f], [], 0
            continue
        cur_f.append(f)
        cur_s.append(d)
        if d is not None and sign == 0 and abs(d[axis]) >= PANO_ROW_TURN:
            sign = 1 if d[axis] > 0 else -1
    rows.append((cur_f, cur_s))
    return axis, rows, between


def _row_ok(steps: list[Step], axis: int, min_span: float) -> bool:
    certain = [d for d in steps if d is not None]
    if not certain:
        return False
    span = sum(d[axis] for d in certain)
    moving = [d[axis] for d in certain if abs(d[axis]) >= 0.01]
    same = sum(1 for v in moving if (v > 0) == (span > 0))
    return abs(span) >= min_span and bool(moving) and same / len(moving) >= PANO_DIRECTION


def _extent(start: float, steps: list[Step], axis: int) -> tuple[float, float, float]:
    """Positions of a row's frames along the pan axis (frame widths): (low, high + 1, end)."""
    pos, low, high = start, start, start
    for d in steps:
        if d is not None:
            pos += d[axis]
        low, high = min(low, pos), max(high, pos)
    return low, high + 1.0, pos


def _multi_row(frames: list[Frame], steps: list[Step]) -> list[list[Frame]]:
    """Panoramas in a run: single rows (the usual rule) and rows joined into one panorama
    (a serpentine: left → right, tilt, right → left; any number of rows)."""
    if len(frames) < 2:
        return []
    axis, rows, between = _rows(frames, steps)
    if len(rows) == 1:
        return [frames] if _pano_piece(frames, steps) else []
    # Positions of each row along the pan axis, the steps between rows included.
    extents, pos = [], 0.0
    for i, (_f, st) in enumerate(rows):
        low, high, pos = _extent(pos, st, axis)
        extents.append((low, high))
        if i < len(between) and (b := between[i]) is not None:
            pos += b[axis]
    found: list[list[Frame]] = []
    i = 0
    while i < len(rows):
        group = [i]
        tilt = 0
        while group[-1] + 1 < len(rows):
            j = group[-1]
            b = between[j]
            if b is None or not (PANO_CROSS < abs(b[1 - axis]) <= PANO_STEP_MAX):
                break
            sign = 1 if b[1 - axis] > 0 else -1
            if tilt and sign != tilt:
                break
            (l1, h1), (l2, h2) = extents[j], extents[j + 1]
            overlap = min(h1, h2) - max(l1, l2)
            if overlap < PANO_ROW_OVERLAP * min(h1 - l1, h2 - l2):
                break
            if not (_row_ok(rows[j][1], axis, PANO_SPAN / 2) and _row_ok(rows[j + 1][1], axis, PANO_SPAN / 2)):
                break
            tilt = sign
            group.append(j + 1)
        if len(group) >= 2:
            members = [f for k in group for f in rows[k][0]]
            all_steps = [d for k in group for d in rows[k][1]] + [between[k] for k in group[:-1]]
            certain = sum(1 for d in all_steps if d is not None)
            if len(members) >= PANO_MIN_FRAMES and certain >= (1 - PANO_UNCERTAIN) * len(all_steps):
                found.append(members)
                i = group[-1] + 1
                continue
        row_frames, row_steps = rows[i]
        if _pano_piece(row_frames, row_steps):
            found.append(row_frames)
        i += 1
    return found


def _panoramas(frames: Sequence[Frame], pairs: Mapping[tuple[str, str], PanoPair]) -> list[list[Frame]]:
    """Rule 7: runs whose content pans steadily one way by more than a frame width."""
    found: list[list[Frame]] = []
    for run in _pano_runs(frames):
        piece: list[Frame] = [run[0]]
        steps: list[tuple[float, float] | None] = []
        for a, b in zip(run, run[1:], strict=False):
            p = pairs.get((a.key, b.key))
            if p is not None and p.peak < PANO_PEAK:
                piece.append(b)
                steps.append(None)  # uncertain: keeps the run together, counts for nothing
                continue
            if p is not None and max(abs(p.dx), abs(p.dy)) <= PANO_STEP_MAX:
                piece.append(b)
                steps.append((p.dx, p.dy))
                continue
            found.extend(_multi_row(piece, steps))
            piece, steps = [b], []
        found.extend(_multi_row(piece, steps))
    return found


def _structure(a: object, b: object) -> float | None:
    """How alike two photos' structure is (pHash, insensitive to brightness); None if unknown."""
    if not isinstance(a, Descriptor) or not isinstance(b, Descriptor):
        return None
    return 1.0 - (a.phash ^ b.phash).bit_count() / 64.0


def _same_framing(run: Sequence[Frame], descriptors: Mapping[str, object], limit: float) -> bool:
    for a, b in zip(run, run[1:], strict=False):
        sim = _structure(descriptors.get(a.key), descriptors.get(b.key))
        if sim is None or sim < limit:
            return False
    return True


def _regular_exposures(shots: Sequence[ShotInfo]) -> bool:
    evs = [s.exposure_value for s in shots]
    if any(v is None for v in evs):
        return False
    values = sorted(v for v in evs if v is not None)
    diffs = [b - a for a, b in zip(values, values[1:], strict=False)]
    return bool(diffs) and min(diffs) >= PATTERN_MIN_STEP_EV - 0.01 and max(diffs) - min(diffs) <= 0.12


def _unmarked_brackets(frames: Sequence[Frame], descriptors: Mapping[str, object]
                       ) -> list[tuple[StackKind, list[Frame]]]:
    """Rule 6 (research T5): regular exposure / ISO steps or a stepping focus distance, one
    framing, in quick single shots (never bursts)."""
    def single(f: Frame) -> bool:
        s = f.shot
        return s is not None and s.drive in (Drive.SINGLE, Drive.UNKNOWN) and s.composite is CompositeKind.NONE

    def joins(prev: Frame, f: Frame) -> bool:
        gap = _seconds(prev, f)
        return gap is not None and gap <= FOCUS_GAP and _same_lens(prev.shot, f.shot)

    out: list[tuple[StackKind, list[Frame]]] = []
    for run in _runs([f for f in frames if single(f)], joins):
        i = 0
        while i < len(run) - 2:
            found = _bracket_at(run, i, descriptors)
            if found is None:
                i += 1
                continue
            out.append(found)
            i += len(found[1])
    return out


def _bracket_at(run: list[Frame], i: int, descriptors: Mapping[str, object]
                ) -> tuple[StackKind, list[Frame]] | None:
    # Exposure / ISO: the longest quick window from i with regular steps.
    for j in range(min(len(run), i + PATTERN_MAX_FRAMES), i + 2, -1):
        window = run[i:j]
        if any((g := _seconds(a, b)) is None or g > _quick_gap(a) for a, b in zip(window, window[1:], strict=False)):
            continue
        shots = [f.shot for f in window if f.shot is not None]
        if _regular_exposures(shots) and _same_framing(window, descriptors, SAME_FRAMING):
            iso_steps = _log2_spread([s.iso for s in shots]) >= MIN_STEP_EV - 0.01
            others = _log2_spread([s.exposure_time for s in shots]) + 2 * _log2_spread([s.f_number for s in shots])
            kind = StackKind.ISO_BRACKET if iso_steps and others < 0.1 else StackKind.EXPOSURE_BRACKET
            return kind, window
    # Focus: same exposure, the recorded focus distance stepping one way.
    window = [run[i]]
    for f in run[i + 1:]:
        a, b = window[-1].shot, f.shot
        if a is None or b is None or a.focus_distance is None or b.focus_distance is None:
            break
        if not _ev_close(a, b, 0.05) or b.focus_distance == a.focus_distance:
            break
        if len(window) >= 2:
            prev = window[-2].shot
            assert prev is not None and prev.focus_distance is not None
            if (b.focus_distance > a.focus_distance) != (a.focus_distance > prev.focus_distance):
                break
        window.append(f)
    if len(window) >= 3 and _same_framing(window, descriptors, SAME_FRAMING_FOCUS):
        return StackKind.FOCUS_BRACKET, window
    return None


def suggest_patterns(frames: Sequence[Frame], descriptors: Mapping[str, object],
                     pano_pairs: Mapping[tuple[str, str], PanoPair]) -> list[tuple[StackKind, list[Frame]]]:
    """Rules 6–7: suggested panoramas (first) and unmarked brackets (US3)."""
    found: list[tuple[StackKind, list[Frame]]] = [(StackKind.PANORAMA, run) for run in _panoramas(frames, pano_pairs)]
    used = {f.key for _k, run in found for f in run}
    found.extend(_unmarked_brackets([f for f in frames if f.key not in used], descriptors))
    return found


# --------------------------------------------------------------------------------------------
# Edits (data-model.md transitions); each returns one StackChange
# --------------------------------------------------------------------------------------------


def confirm(stack: Stack) -> StackChange:
    return StackChange((stack,), (replace(stack, origin=StackOrigin.CONFIRMED),), "Confirm stack")


def create(keys: Sequence[str], existing: Sequence[Stack], order: Sequence[str], *, folder: str,
           shots: Mapping[str, ShotInfo | None] | None = None, by_folder: bool = True) -> StackChange:
    """One USER stack of the selected photos; selected stacks are merged into it whole.

    Feature 012: photos of two folders make no stack (``FolderBoundaryError``)."""
    involved = [s for s in existing if set(s.members) & set(keys)]
    members = set(keys) | {k for s in involved for k in s.members}
    if by_folder and len({subfolder_of(k) for k in members}) > 1:
        raise FolderBoundaryError("Stacks stay within their folder")
    pos = {k: i for i, k in enumerate(order)}
    ordered = tuple(sorted(members, key=lambda k: (pos.get(k, len(pos)), k)))
    kinds = {s.kind for s in involved}
    kind = kinds.pop() if len(kinds) == 1 else StackKind.MIXED
    if involved:
        first = min(involved, key=lambda s: min(pos.get(k, len(pos)) for k in s.members))
        cover = first.cover
    else:
        cover = default_cover(kind, ordered, shots or {})
    new = Stack(uuid.uuid4().hex, folder, kind, ordered, cover, StackOrigin.USER)
    return StackChange(tuple(involved), (new,), "Make stack")


def remove(stack: Stack, keys: Iterable[str]) -> StackChange:
    """The frames ``keys`` leave the stack; with fewer than two left it is dissolved."""
    gone = set(keys)
    left = tuple(k for k in stack.members if k not in gone)
    if len(left) < 2:
        return StackChange((stack,), (), "Take out of stack", (stack.members,))
    cover = stack.cover if stack.cover in left else left[(len(left) - 1) // 2]
    return StackChange((stack,), (replace(stack, members=left, cover=cover, origin=StackOrigin.USER),),
                       "Take out of stack")


def dissolve(stack: Stack) -> StackChange:
    """Remove the stack; its member set is not suggested or recognised again (FR-017)."""
    return StackChange((stack,), (), "Dissolve stack", (stack.members,))


def set_cover(stack: Stack, key: str) -> StackChange:
    origin = stack.origin if stack.is_kept_by_recognition else StackOrigin.USER
    return StackChange((stack,), (replace(stack, cover=key, origin=origin),), "Set cover")
