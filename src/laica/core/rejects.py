"""Suggested rejects (feature 006): reasons from quality measurements, cautious by design.

Pure rules (contracts/suggestion-rules.md, version 1, provisional until calibrated): a photo's
stored ``QualityMeasure`` plus its context (stack role, faces) gives zero or more ``ReasonHit``s;
the user's decision and answer (``SuggestionState``) decide whether it is in the "Suggested to
remove" section. Nothing here changes a decision (constitution Principle II).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from laica.core.models import Mark, SuggestionState, SuggestionStatus
from laica.core.quality import QualityMeasure


class Reason(StrEnum):
    """data-model.md Reason; the order is the section's heading order."""

    BLACK = "BLACK"
    BLURRED = "BLURRED"
    SUBJECT_SOFT = "SUBJECT_SOFT"
    WHITE = "WHITE"
    EXPOSURE = "EXPOSURE"
    ACCIDENTAL = "ACCIDENTAL"
    EYES_CLOSED = "EYES_CLOSED"
    DUPLICATE = "DUPLICATE"


ORDER = {r: i for i, r in enumerate(Reason)}
LABELS = {
    Reason.BLACK: "Black frame",
    Reason.BLURRED: "Blurred",
    Reason.SUBJECT_SOFT: "Subject out of focus",
    Reason.WHITE: "White frame",
    Reason.EXPOSURE: "Badly exposed",
    Reason.ACCIDENTAL: "Accidental shot",
    Reason.EYES_CLOSED: "Eyes closed",
    Reason.DUPLICATE: "Weaker near-duplicate",
}
SECTION_REASONS = tuple(r for r in Reason if r is not Reason.DUPLICATE)  # DUPLICATE stays in the group


FACE_SEEN = 0.04  # faces at least this wide (share of the photo) count as "a sharp face keeps it"


class Level(StrEnum):
    CAUTIOUS = "cautious"
    NORMAL = "normal"
    OFF = "off"


class Role(StrEnum):
    """A culling unit's stack role (rule 3)."""

    NONE = "NONE"
    BRACKET = "BRACKET"  # exposure bracket / HDR: dark and bright frames on purpose
    PANORAMA = "PANORAMA"  # frames of sky or water on purpose
    FOCUS = "FOCUS"  # focus / aperture bracket: soft frames on purpose


@dataclass(frozen=True)
class Limits:
    """contracts/suggestion-rules.md "Constants" for one level."""

    black_p99: float
    black_share: float
    white_p01: float
    white_share: float
    blur_peak: float
    subject_ratio: float
    subject_peak_min: float
    face_min_width: float
    dark_p99: float  # underexposed: even the brightest 1 % stays at or below this (night lights keep it high)
    bright_share: float  # overexposed: at least this share is blown out …
    bright_p01: float  # … and even the darkest 1 % is at least this bright (no dark detail left)
    structure_min: float  # "Blurred" needs at least this share of tiles with something to be sharp
    subject_max: float  # "Subject out of focus": the sharpest face is also soft on its own (≤ this)
    face_soft: float  # … confirmed on the faces themselves: the sharpest face's own focus (≤ this)
    accidental_std: float
    accidental_detail: float
    eyes_closed: float
    dup_sim: float
    dup_gap: float  # seconds
    dup_ratio: float


LIMITS = {
    Level.CAUTIOUS: Limits(
        black_p99=0.05, black_share=0.98, white_p01=0.95, white_share=0.98, blur_peak=0.30,
        subject_ratio=0.20, subject_peak_min=0.80, face_min_width=0.08, dark_p99=0.12, bright_share=0.55,
        bright_p01=0.35, structure_min=0.15, subject_max=0.25, face_soft=0.30, accidental_std=0.04,
        accidental_detail=0.05, eyes_closed=0.90, dup_sim=0.92, dup_gap=2.0, dup_ratio=0.60),
    Level.NORMAL: Limits(
        black_p99=0.08, black_share=0.95, white_p01=0.92, white_share=0.95, blur_peak=0.45,
        subject_ratio=0.30, subject_peak_min=0.70, face_min_width=0.06, dark_p99=0.20, bright_share=0.45,
        bright_p01=0.25, structure_min=0.10, subject_max=0.30, face_soft=0.35, accidental_std=0.06,
        accidental_detail=0.08, eyes_closed=0.80, dup_sim=0.90, dup_gap=3.0, dup_ratio=0.70),
}


@dataclass(frozen=True)
class FaceBox:
    """A found face (feature 005): box as fractions of the photo, eye state if measured."""

    box: tuple[float, float, float, float]
    eyes_closed: float | None = None
    focus: float | None = None  # measured on the face itself (quality.face_focus); NaN: cannot judge


@dataclass(frozen=True)
class ReasonHit:
    reason: Reason
    strength: float  # 0 at the limit, 1 at an extreme (rule 11)
    detail: str

    @property
    def label(self) -> str:
        return LABELS[self.reason]


@dataclass(frozen=True)
class Entry:
    """A photo in the "Suggested to remove" section."""

    key: str
    hits: tuple[ReasonHit, ...]
    confirmed: bool  # rejected from the section (stays there, shown as rejected)

    @property
    def reasons(self) -> tuple[Reason, ...]:
        return tuple(h.reason for h in self.hits)

    @property
    def first(self) -> Reason:
        return min(self.reasons, key=ORDER.__getitem__)


def _ramp(value: float, limit: float, extreme: float) -> float:
    """0 at ``limit``, 1 at ``extreme`` (either direction)."""
    if limit == extreme:
        return 1.0
    return max(0.0, min(1.0, (value - limit) / (extreme - limit)))


def _pct(v: float) -> str:
    return f"{round(v * 100)} %"


def judge(m: QualityMeasure, *, role: Role = Role.NONE, faces: Sequence[FaceBox] = (),
          level: Level = Level.CAUTIOUS, off: Iterable[Reason] = ()) -> tuple[ReasonHit, ...]:
    """The reasons that apply to one culling unit (rules 3–9); sorted in section order."""
    if level is Level.OFF:
        return ()
    lim = LIMITS[level]
    skip = set(off)
    hits: list[ReasonHit] = []
    usable = [f for f in faces if f.box[2] >= lim.face_min_width]  # faces large enough to be the subject
    seen = [f for f in faces if f.box[2] >= FACE_SEEN]  # any of these being sharp keeps the photo
    face_sharp = [v for f in seen if not math.isnan(v := m.area_max(f.box))]
    exposure_ok = role is not Role.BRACKET

    raw_black = m.p99 <= lim.black_p99 and m.black >= lim.black_share
    raw_white = m.p01 >= lim.white_p01 and m.white >= lim.white_share
    if not exposure_ok and (raw_black or raw_white):
        return ()  # a bracket's dark / bright frame on purpose: nothing to judge (rule 3)
    is_black, is_white = raw_black, raw_white
    if is_black:
        hits.append(ReasonHit(Reason.BLACK, _ramp(m.p99, lim.black_p99, 0.0),
                              f"Almost completely black ({_pct(m.black)} of the photo)"))
    if is_white:
        hits.append(ReasonHit(Reason.WHITE, _ramp(m.p01, lim.white_p01, 1.0),
                              f"Almost completely white ({_pct(m.white)} of the photo)"))
    sharpness_ok = role is not Role.FOCUS
    blurred = (sharpness_ok and not is_black and not is_white and m.white < 0.4 and m.peak <= lim.blur_peak
               and all(s <= lim.blur_peak for s in face_sharp))
    if blurred:
        accidental = (role is not Role.PANORAMA and m.std <= lim.accidental_std
                      and m.detail <= lim.accidental_detail)
        if accidental:
            hits.append(ReasonHit(Reason.ACCIDENTAL, _ramp(m.std, lim.accidental_std, 0.0),
                                  f"Almost no content: contrast {_pct(m.std)}, nothing sharp"))
        elif m.detail >= lim.structure_min:  # enough structure to judge (not a dark scene of lights)
            hits.append(ReasonHit(Reason.BLURRED, _ramp(m.peak, lim.blur_peak, 0.0),
                                  f"Nothing is in focus: sharpest edges {_pct(m.peak)} of a focused edge"))
    elif sharpness_ok and usable and face_sharp and not is_black and not is_white:
        focus = [f.focus for f in seen]
        known = [v for v in focus if v is not None and not math.isnan(v)]
        confirmed = all(v is not None for v in focus) and bool(known) and max(known) <= lim.face_soft
        if subject_candidate(m, faces, level) and confirmed:
            n = len(usable)
            n = len(seen)
            who = "The face is" if n == 1 else f"All {n} faces are"
            hits.append(ReasonHit(Reason.SUBJECT_SOFT, _ramp(max(known), lim.face_soft, 0.0),
                                  f"{who} soft (sharpest face {_pct(max(known))} of a focused face, measured on "
                                  "the face); something else is in focus"))
    if exposure_ok and not is_black and not is_white:
        if m.p99 <= lim.dark_p99:
            hits.append(ReasonHit(Reason.EXPOSURE, _ramp(m.p99, lim.dark_p99, 0.0),
                                  f"Underexposed: even the brightest parts reach only {_pct(m.p99)}"))
        elif m.white >= lim.bright_share and m.p01 >= lim.bright_p01:
            hits.append(ReasonHit(Reason.EXPOSURE, _ramp(m.white, lim.bright_share, 1.0),
                                  f"Overexposed: {_pct(m.white)} blown out, no dark parts left"))
    measured = [f for f in usable if f.eyes_closed is not None]
    if usable and len(measured) == len(usable) and all(
            (f.eyes_closed or 0.0) >= lim.eyes_closed for f in measured):
        hits.append(ReasonHit(Reason.EYES_CLOSED, min(f.eyes_closed or 0.0 for f in measured),
                              "Eyes closed" if len(measured) == 1 else f"Eyes closed on all {len(measured)} faces"))
    return tuple(sorted((h for h in hits if h.reason not in skip), key=lambda h: ORDER[h.reason]))


def subject_candidate(m: QualityMeasure, faces: Sequence[FaceBox], level: Level = Level.CAUTIOUS) -> bool:
    """The coarse tiles suggest "Subject out of focus" (rule 6): the faces must then be measured
    themselves (``FaceBox.focus``) before it is suggested."""
    if level is Level.OFF:
        return False
    lim = LIMITS[level]
    if not any(f.box[2] >= lim.face_min_width for f in faces):
        return False
    face_sharp = [v for f in faces if f.box[2] >= FACE_SEEN and not math.isnan(v := m.area_max(f.box))]
    if not face_sharp or m.peak < lim.subject_peak_min:
        return False
    best = max(face_sharp)
    return best <= lim.subject_ratio * m.peak and best <= lim.subject_max


def entry(key: str, hits: Sequence[ReasonHit], mark: Mark, state: SuggestionState | None,
          signature: str) -> Entry | None:
    """Section membership (rules 1, 12): open suggestions and rejected ones (CONFIRMED); never a
    photo the user decided on without a suggestion; dismissed reasons stay away for the same file."""
    if state is not None and state.signature != signature:
        state = None  # the file changed: earlier answers no longer apply
    hits = [h for h in hits if h.reason in SECTION_REASONS]
    if state is not None and state.state is SuggestionStatus.CONFIRMED and mark is Mark.REJECT:
        kept = [h for h in hits if h.reason.value in state.reasons] or hits
        if not kept:  # rejected for a reason that no longer applies (e.g. switched off): still shown
            kept = [ReasonHit(Reason(r), 0.0, LABELS[Reason(r)]) for r in state.reasons
                    if r in Reason.__members__ and Reason(r) in SECTION_REASONS]
        return Entry(key, tuple(kept), True) if kept else None
    if mark is not Mark.NONE:
        return None
    if state is not None and state.state is SuggestionStatus.DISMISSED:
        hits = [h for h in hits if h.reason.value not in state.reasons]
    return Entry(key, tuple(hits), False) if hits else None


def section_order(entries: Iterable[Entry], times: Mapping[str, datetime | None]) -> list[Entry]:
    """Rule 13: by first reason, then capture time, then key."""
    def key(e: Entry) -> tuple[int, int, datetime, str]:
        t = times.get(e.key)
        if t is not None and t.tzinfo is not None:
            t = t.replace(tzinfo=None)
        return (ORDER[e.first], t is None, t or datetime.min, e.key)

    return sorted(entries, key=key)


# --------------------------------------------------------------------------------------------
# Weaker near-duplicates (rule 10, research R7) — inside one group, opt-in
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class DupMember:
    key: str
    time: datetime | None
    sharpness: float  # the sharpest usable face if the photo has faces, else ``peak``
    kept: bool  # marked keep by the user: never marked


def duplicate_marks(members: Sequence[DupMember], similar: Callable[[str, str], float | None],
                    level: Level = Level.CAUTIOUS) -> dict[str, str]:
    """``weaker frame → the sharper frame it lost to`` within one group.

    Duplicate sets: neighbours in time ≤ ``dup_gap`` apart whose descriptor similarity is
    ≥ ``dup_sim`` (chained). In each set the sharpest frame is the reference and never marked;
    frames ≤ ``dup_ratio`` × its sharpness are marked, except frames marked keep.
    """
    if level is Level.OFF or len(members) < 2:
        return {}
    lim = LIMITS[level]

    def when(m: DupMember) -> datetime:
        t = m.time or datetime.min
        return t.replace(tzinfo=None) if t.tzinfo is not None else t

    ordered = sorted(members, key=lambda m: (m.time is None, when(m), m.key))
    sets: list[list[DupMember]] = [[ordered[0]]]
    for prev, cur in zip(ordered, ordered[1:], strict=False):
        close = (prev.time is not None and cur.time is not None
                 and abs((when(cur) - when(prev)).total_seconds()) <= lim.dup_gap)
        sim = similar(prev.key, cur.key) if close else None
        if close and sim is not None and sim >= lim.dup_sim:
            sets[-1].append(cur)
        else:
            sets.append([cur])
    out: dict[str, str] = {}
    for group in sets:
        if len(group) < 2:
            continue
        ref = max(group, key=lambda m: (m.sharpness, m.kept, m.key))
        for m in group:
            if m is ref or m.kept:
                continue
            if m.sharpness <= lim.dup_ratio * ref.sharpness:
                out[m.key] = ref.key
    return out
