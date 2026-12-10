"""Suggestion rules (feature 006, contracts/suggestion-rules.md): T013, T024, T027, T041, T049."""

from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pytest

from laica.core import quality as Q
from laica.core.models import Mark, SuggestionState, SuggestionStatus
from laica.core.rejects import (
    DupMember,
    FaceBox,
    Level,
    Reason,
    Role,
    SubjectBox,
    duplicate_marks,
    entry,
    judge,
    section_order,
    subject_candidate,
    subject_focus_needed,
)
from tests.helpers import quality_images as q

SHARP = q.sharp_texture()
FACE_BOX = (0.42, 0.35, 0.15, 0.2)


def reasons(img: q.Grey, **kw: object) -> list[Reason]:
    return [h.reason for h in judge(Q.measure(img), **kw)]  # type: ignore[arg-type]


# -- single-photo reasons (rules 3-8) ---------------------------------------------------------


def test_clear_failures_are_suggested() -> None:
    assert reasons(q.black()) == [Reason.BLACK]
    assert reasons(q.white()) == [Reason.WHITE]
    assert reasons(q.blurred(SHARP, 8)) == [Reason.BLURRED]
    assert reasons(q.pocket_shot()) == [Reason.ACCIDENTAL]  # listed instead of BLURRED


def test_good_photos_are_not_suggested() -> None:
    for img in (SHARP, q.night_sky(), q.low_key_portrait(), q.dark_but_sharp(),
                q.sharp_area(SHARP, (0.4, 0.3, 0.2, 0.3))):  # panning: sharp subject, soft background
        assert reasons(img) == []


def test_stack_roles() -> None:
    dark, _mid, bright = q.exposure_frames()
    black = Q.measure(q.black())
    assert judge(black, role=Role.BRACKET) == ()  # bracket frames: no exposure reasons (rule 3)
    assert [h.reason for h in judge(Q.measure(dark), role=Role.BRACKET)] == []
    assert [h.reason for h in judge(Q.measure(bright), role=Role.BRACKET)] == []
    pocket = Q.measure(q.pocket_shot())
    assert [h.reason for h in judge(pocket, role=Role.PANORAMA)] == []  # never ACCIDENTAL; no structure to judge


def test_exposure_judges_the_bright_end_not_the_dark_share() -> None:
    img = q.sharp_texture(level=0.5)
    img[:, : int(img.shape[1] * 0.8)] = 0.0  # a night shot: 80 % black, lit detail in the rest
    assert reasons(img) == []
    assert reasons(q.night_sky()) == []
    under = q.sharp_texture(level=0.05, contrast=0.05)  # everything dim, even the brightest parts
    assert Reason.EXPOSURE in reasons(under) and Reason.BLACK not in reasons(under)
    over = np.clip(q.sharp_texture(level=0.9) + 0.3, 0, 1).astype(np.float32)  # blown out, nothing dark
    assert Reason.EXPOSURE in reasons(over)
    snow = q.sharp_texture(level=0.9)
    snow[:, :40] = 0.05  # snow with a dark tree: dark detail left
    snow = np.clip(snow + 0.3, 0, 1).astype(np.float32)
    snow[:, :40] = 0.05
    assert Reason.EXPOSURE not in reasons(snow)


def test_levels_and_switches() -> None:
    soft = q.blurred(SHARP, 2)
    m = Q.measure(soft)
    cautious, normal = judge(m), judge(m, level=Level.NORMAL)
    assert len(normal) >= len(cautious)
    assert judge(Q.measure(q.black()), level=Level.OFF) == ()
    assert judge(Q.measure(q.black()), off={Reason.BLACK}) == ()


def test_hits_explain_themselves() -> None:
    (hit,) = judge(Q.measure(q.blurred(SHARP, 8)))
    assert hit.label == "Blurred" and "Nothing is in focus" in hit.detail and 0 <= hit.strength <= 1


# -- subject out of focus, by faces (rule 6, T027) ---------------------------------------------


def test_soft_face_with_sharp_background_is_suggested() -> None:
    img = q.soft_area(SHARP, (0.4, 0.3, 0.2, 0.3))
    m = Q.measure(img)
    assert subject_candidate(m, [FaceBox(FACE_BOX)])
    assert judge(m, faces=[FaceBox(FACE_BOX)]) == ()  # not before the face itself is measured
    focus = Q.face_focus(img, [FACE_BOX])
    assert focus[0] < 0.3
    hits = judge(m, faces=[FaceBox(FACE_BOX, None, focus[0])])
    assert [h.reason for h in hits] == [Reason.SUBJECT_SOFT] and "face is soft" in hits[0].detail
    assert judge(m, faces=[FaceBox(FACE_BOX, None, 0.6)]) == ()  # the face itself is sharp enough


def test_face_focus_measures_the_face() -> None:
    sharp_face = Q.face_focus(SHARP, [FACE_BOX])[0]
    soft_face = Q.face_focus(q.soft_area(SHARP, (0.4, 0.3, 0.2, 0.3)), [FACE_BOX])[0]
    assert sharp_face > 0.6 and soft_face < 0.3
    import math

    assert math.isnan(Q.face_focus(q.black(), [FACE_BOX])[0])  # nothing to judge


def test_a_sharp_face_further_back_keeps_the_photo() -> None:
    img = q.soft_area(SHARP, (0.4, 0.3, 0.2, 0.3))  # large face in front: soft
    small_sharp = FaceBox((0.05, 0.05, 0.06, 0.08), None, 0.9)  # smaller face behind: sharp
    assert not subject_candidate(Q.measure(img), [FaceBox(FACE_BOX, None, 0.1), small_sharp])
    assert judge(Q.measure(img), faces=[FaceBox(FACE_BOX, None, 0.1), small_sharp]) == ()


def test_faces_too_small_or_absent_are_not_judged() -> None:
    m = Q.measure(q.soft_area(SHARP, (0.4, 0.3, 0.2, 0.3)))
    assert judge(m, faces=[FaceBox((0.45, 0.4, 0.02, 0.03))]) == ()
    assert judge(m) == ()


def test_blurred_wins_over_subject_soft() -> None:
    hits = judge(Q.measure(q.blurred(SHARP, 8)), faces=[FaceBox(FACE_BOX)])
    assert [h.reason for h in hits] == [Reason.BLURRED]


# -- subject out of focus without a face (rule 6b, feature 007 T017) ---------------------------

SUBJECT = (0.35, 0.3, 0.3, 0.4)


def test_soft_subject_with_sharp_background_is_suggested() -> None:
    img = q.soft_area(SHARP, SUBJECT)
    m = Q.measure(img)
    subj = SubjectBox(SUBJECT, "dog")
    assert subject_candidate(m, [], subject=subj)
    assert subject_focus_needed(m, [], subj)
    assert judge(m, subject=subj) == ()  # not before the subject itself is measured
    hits = judge(m, subject=SubjectBox(SUBJECT, "dog", 0.12))
    assert [h.reason for h in hits] == [Reason.SUBJECT_SOFT]
    assert "subject (dog) is soft" in hits[0].detail and "measured on the subject" in hits[0].detail
    unnamed = judge(m, subject=SubjectBox(SUBJECT, None, 0.12))
    assert "The subject is soft" in unnamed[0].detail
    assert judge(m, subject=SubjectBox(SUBJECT, "dog", 0.6)) == ()  # the subject itself is sharp


def test_subject_soft_levels() -> None:
    m = Q.measure(q.soft_area(SHARP, SUBJECT))
    between = SubjectBox(SUBJECT, None, 0.33)  # above cautious (0.30), below normal (0.35)
    assert judge(m, subject=between) == ()
    assert [h.reason for h in judge(m, subject=between, level=Level.NORMAL)] == [Reason.SUBJECT_SOFT]


def test_sharp_subject_on_soft_background_is_kept() -> None:
    img = q.sharp_area(SHARP, SUBJECT)
    m = Q.measure(img)
    subj = SubjectBox(SUBJECT, "flower", 0.9)
    assert not subject_candidate(m, [], subject=subj)
    assert judge(m, subject=subj) == ()


def test_sharp_subject_vetoes_blurred() -> None:
    small = (0.45, 0.42, 0.08, 0.12)
    img = q.sharp_area(SHARP, small, radius=10)
    m = Q.measure(img)
    assert Reason.BLURRED in [h.reason for h in judge(m)]  # without a subject: blurred
    subj = SubjectBox(small, None)
    assert subject_focus_needed(m, [], subj)
    assert judge(m, subject=subj) == ()  # waits for the subject's focus
    assert judge(m, subject=SubjectBox(small, None, 0.8)) == ()  # sharp subject (FR-005)
    soft = [h.reason for h in judge(m, subject=SubjectBox(small, None, 0.1))]
    assert soft == [Reason.BLURRED]
    import math

    assert [h.reason for h in judge(m, subject=SubjectBox(small, None, math.nan))] == [Reason.BLURRED]


def test_faces_take_priority_over_the_subject() -> None:
    img = q.soft_area(SHARP, SUBJECT)
    m = Q.measure(img)
    sharp_face = FaceBox((0.05, 0.05, 0.06, 0.08), None, 0.9)  # a sharp face elsewhere
    soft_subject = SubjectBox(SUBJECT, "dog", 0.1)
    assert not subject_candidate(m, [sharp_face], subject=soft_subject)
    assert not subject_focus_needed(m, [sharp_face], soft_subject)
    assert judge(m, faces=[sharp_face], subject=soft_subject) == ()


def test_subject_too_small_or_focus_bracket() -> None:
    img = q.soft_area(SHARP, (0.45, 0.4, 0.06, 0.1))
    m = Q.measure(img)
    tiny = SubjectBox((0.45, 0.4, 0.06, 0.1), None, 0.05)
    assert not subject_candidate(m, [], subject=tiny)
    assert judge(m, subject=tiny) == ()
    m2 = Q.measure(q.soft_area(SHARP, SUBJECT))
    assert judge(m2, role=Role.FOCUS, subject=SubjectBox(SUBJECT, None, 0.1)) == ()
    assert not subject_focus_needed(m2, [], SubjectBox(SUBJECT, None), role=Role.FOCUS)


# -- eyes closed (rule 9, T049) ------------------------------------------------------------------


def test_eyes_closed_only_when_every_face_is_closed() -> None:
    m = Q.measure(SHARP)
    closed, open_ = FaceBox(FACE_BOX, 0.97), FaceBox((0.1, 0.1, 0.1, 0.15), 0.1)
    assert [h.reason for h in judge(m, faces=[closed])] == [Reason.EYES_CLOSED]
    assert judge(m, faces=[closed, open_]) == ()
    assert judge(m, faces=[FaceBox(FACE_BOX, None)]) == ()  # not measured


# -- section membership and answers (rules 1, 12, 13; T024) --------------------------------------


def _hits(img: q.Grey) -> tuple:  # type: ignore[type-arg]
    return judge(Q.measure(img))


def test_user_decisions_win() -> None:
    hits = _hits(q.black())
    assert entry("a", hits, Mark.NONE, None, "s") is not None
    assert entry("a", hits, Mark.KEEP, None, "s") is None
    assert entry("a", hits, Mark.REJECT, None, "s") is None  # rejected by hand: stays in its group


def test_confirmed_stays_in_the_section() -> None:
    hits = _hits(q.black())
    st = SuggestionState(SuggestionStatus.CONFIRMED, ("BLACK",), "s")
    e = entry("a", hits, Mark.REJECT, st, "s")
    assert e is not None and e.confirmed and e.reasons == (Reason.BLACK,)
    # rejected, then its reason switched off: still shown as rejected
    e2 = entry("a", (), Mark.REJECT, st, "s")
    assert e2 is not None and e2.confirmed
    # confirmed, but the mark was taken back another way: an open suggestion again
    e3 = entry("a", hits, Mark.NONE, st, "s")
    assert e3 is not None and not e3.confirmed


def test_dismissed_reasons_stay_away_until_the_file_changes() -> None:
    hits = _hits(q.black())
    st = SuggestionState(SuggestionStatus.DISMISSED, ("BLACK",), "s")
    assert entry("a", hits, Mark.NONE, st, "s") is None
    assert entry("a", hits, Mark.NONE, st, "other") is not None  # changed file: answer void


def test_a_new_reason_is_shown_alone() -> None:
    img = q.soft_area(SHARP, (0.4, 0.3, 0.2, 0.3))
    hits = judge(Q.measure(img), faces=[FaceBox(FACE_BOX, 0.99, 0.1)])
    assert {h.reason for h in hits} == {Reason.SUBJECT_SOFT, Reason.EYES_CLOSED}
    st = SuggestionState(SuggestionStatus.DISMISSED, ("SUBJECT_SOFT",), "s")
    e = entry("a", hits, Mark.NONE, st, "s")
    assert e is not None and e.reasons == (Reason.EYES_CLOSED,)


def test_section_order() -> None:
    t = datetime(2026, 1, 1, 10)
    black, blur = _hits(q.black()), _hits(q.blurred(SHARP, 8))
    es = [entry("b2", blur, Mark.NONE, None, "s"), entry("k", black, Mark.NONE, None, "s"),
          entry("b1", blur, Mark.NONE, None, "s")]
    ordered = section_order([e for e in es if e], {"b1": t, "b2": t + timedelta(seconds=5), "k": t + timedelta(1)})
    assert [e.key for e in ordered] == ["k", "b1", "b2"]


# -- weaker near-duplicates (rule 10, T041) ------------------------------------------------------


def test_weaker_near_duplicates() -> None:
    t = datetime(2026, 1, 1, 10)
    ms = [DupMember("a", t, 1.0, False), DupMember("b", t + timedelta(seconds=1), 0.4, False),
          DupMember("c", t + timedelta(seconds=2), 0.5, True),  # kept: never marked
          DupMember("d", t + timedelta(seconds=3), 0.9, False),  # not much softer
          DupMember("e", t + timedelta(seconds=30), 0.1, False)]  # too far in time: its own set
    marks = duplicate_marks(ms, lambda _a, _b: 0.97)
    assert marks == {"b": "a"}
    assert duplicate_marks(ms, lambda _a, _b: 0.5) == {}  # not alike enough
    assert duplicate_marks(ms, lambda _a, _b: 0.97, Level.OFF) == {}
    # Switched on for one group: the whole group, regardless of time or likeness (feature 009).
    whole = duplicate_marks(ms, lambda _a, _b: 0.1, whole_group=True)
    assert whole == {"b": "a", "e": "a"}
    assert duplicate_marks(ms, lambda _a, _b: 0.1, Level.OFF, whole_group=True) == {}


@pytest.mark.parametrize("n", [1, 0])
def test_duplicates_need_two(n: int) -> None:
    assert duplicate_marks([DupMember("a", datetime(2026, 1, 1), 1.0, False)][:n], lambda _a, _b: 1.0) == {}


def test_focus_brackets_are_never_soft() -> None:
    assert judge(Q.measure(q.blurred(SHARP, 8)), role=Role.FOCUS) == ()


def test_confirmed_duplicate_never_enters_the_section() -> None:
    st = SuggestionState(SuggestionStatus.CONFIRMED, ("DUPLICATE",), "s")
    assert entry("a", (), Mark.REJECT, st, "s") is None
