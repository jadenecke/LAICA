"""Main subject, objects, packing, presence and the grouping signal (feature 007, T005 / T023)."""

from __future__ import annotations

import numpy as np
import pytest

from laica.core import subjects as S
from laica.core.subjects import ObjectBox, SubjectInfo
from tests.helpers.subject_infos import (
    border_filling,
    busy_scene,
    disc_map,
    flat_noise,
    kind,
    named_subject,
    obj,
    two_blobs,
    unnamed_subject,
)


def test_object_names() -> None:
    assert len(S.OBJECT_NAMES) == 80
    assert S.OBJECT_NAMES[S.PERSON] == "person"
    assert len(set(S.OBJECT_NAMES)) == 80


def test_filter_objects_limits() -> None:
    raw = [
        (kind("dog"), (0.1, 0.1, 0.3, 0.3), 0.9),
        (kind("cat"), (0.1, 0.1, 0.3, 0.3), S.SHOW_CONFIDENCE - 0.01),  # too uncertain
        (kind("cup"), (0.5, 0.5, S.MIN_OBJECT_WIDTH / 2, 0.1), 0.9),  # too narrow
        (99, (0.1, 0.1, 0.3, 0.3), 0.9),  # unknown kind
        (kind("car"), (-0.1, 0.8, 0.3, 0.4), 0.6),  # clipped to the photo
    ]
    kept = S.filter_objects(raw)
    assert [o.name for o in kept] == ["dog", "car"]
    car = kept[1].box
    assert car[0] == 0.0 and car[1] == pytest.approx(0.8) and car[2] == pytest.approx(0.2)
    assert car[3] == pytest.approx(0.2)


def test_filter_objects_keeps_the_most_confident() -> None:
    raw = [(kind("person"), (0.01 * i, 0.1, 0.05, 0.2), 0.5 + i / 200) for i in range(60)]
    kept = S.filter_objects(raw)
    assert len(kept) == S.MAX_OBJECTS
    assert kept[0].confidence == max(c for _k, _b, c in raw)


def test_disc_is_a_clear_subject() -> None:
    info = S.choose_subject(disc_map(radius=0.2), [])
    assert info.clear and info.name is None and not info.from_object
    assert info.area == pytest.approx(np.pi * 0.2 ** 2, abs=0.03)
    assert info.contrast > 0.8
    x, y, w, h = info.box or (0, 0, 0, 0)
    assert x == pytest.approx(0.3, abs=0.04) and w == pytest.approx(0.4, abs=0.07)
    assert y == pytest.approx(0.3, abs=0.04) and h == pytest.approx(0.4, abs=0.07)


def test_two_similar_blobs_stay_together() -> None:
    info = S.choose_subject(two_blobs(), [])
    assert info.clear
    box = info.box or (0, 0, 0, 0)
    assert box[0] < 0.25 and box[0] + box[2] > 0.75


@pytest.mark.parametrize("saliency", [
    disc_map(radius=0.03),  # tiny
    disc_map(radius=0.6),  # most of the photo
    border_filling(),  # a frame-filling background
    flat_noise(),  # nothing stands out
    disc_map(level=0.6, background=0.4) * 0 + 0.5,  # flat
])
def test_no_clear_subject(saliency: np.ndarray) -> None:
    info = S.choose_subject(saliency, [])
    assert not info.clear and info.box is None and info.mask is None


def test_low_contrast_is_not_clear() -> None:
    m = disc_map(level=0.6, background=0.45) + np.random.default_rng(0).uniform(0, 0.4, (256, 256))
    assert not S.choose_subject(m, []).clear


def test_subject_named_by_overlapping_object() -> None:
    info = named_subject("dog", (0.3, 0.3, 0.4, 0.4))
    assert info.clear and info.subject_name == "dog"


def test_far_object_does_not_name_the_subject() -> None:
    info = S.choose_subject(disc_map(centre=(0.3, 0.5), radius=0.15), [obj("car", (0.75, 0.1, 0.2, 0.2))])
    assert info.clear and info.name is None


def test_largest_object_fallback() -> None:
    big = obj("horse", (0.1, 0.1, 0.5, 0.5))
    small = obj("dog", (0.7, 0.7, 0.1, 0.1))
    info = S.choose_subject(flat_noise(), [big, small])
    assert info.clear and info.from_object and info.subject_name == "horse"
    assert info.box == big.box
    # Two objects of similar size: no single subject.
    other = obj("cow", (0.6, 0.1, 0.4, 0.5))
    assert not S.choose_subject(flat_noise(), [big, other]).clear
    # Too small.
    assert not S.choose_subject(None, [obj("cup", (0.4, 0.4, 0.2, 0.2))]).clear


def test_busy_scene_has_no_subject() -> None:
    info = busy_scene()
    assert not info.clear
    assert info.counts() == {"person": 6}


def test_pack_round_trip() -> None:
    info = named_subject("dog", (0.3, 0.3, 0.4, 0.4))
    info = SubjectInfo(info.objects + (obj("ball", (0.8, 0.8, 0.1, 0.1), 0.66),), info.clear, info.box,
                       info.mask, info.area, info.contrast, info.name)
    data = S.pack(info)
    assert len(data) < 260
    back = S.unpack(data)
    assert back.clear and back.name == info.name and back.mask == info.mask
    assert len(back.mask or b"") == 128
    assert back.area == pytest.approx(info.area, abs=1e-3)
    for a, b in zip(back.objects, info.objects, strict=True):
        assert a.kind == b.kind and a.confidence == pytest.approx(b.confidence, abs=1e-3)
        assert a.box == pytest.approx(b.box, abs=1e-3)
    assert S.is_current(data)
    empty = S.unpack(S.pack(SubjectInfo()))
    assert not empty.clear and empty.box is None and empty.objects == ()


def test_other_version_is_stale() -> None:
    data = bytearray(S.pack(SubjectInfo()))
    data[0] = S.SUBJECTS_VERSION + 1
    assert not S.is_current(bytes(data))
    assert not S.is_current(None)


def test_mask_array_upscales() -> None:
    info = unnamed_subject((0.5, 0.5), 0.2)
    full = S.mask_array(info, (200, 300))
    assert full is not None and full.shape == (200, 300)
    assert full[100, 150] and not full[5, 5]
    assert S.mask_array(SubjectInfo(), (10, 10)) is None


def test_tokens_and_counts() -> None:
    info = SubjectInfo((obj("dog", (0, 0, 0.2, 0.2)), obj("person", (0.5, 0, 0.1, 0.3)),
                        obj("person", (0.7, 0, 0.1, 0.3))))
    assert info.tokens() == {"obj:dog", "obj:person"}
    assert info.counts() == {"person": 2, "dog": 1}


# --- grouping signal (T023) -------------------------------------------------------------------


def test_subject_sign_weights() -> None:
    info = named_subject("dog", (0.3, 0.3, 0.4, 0.4))
    sign = S.subject_sign(info)
    assert sign is not None
    assert sign.weights["dog"] == pytest.approx(np.sqrt(0.16) + S.SUBJECT_WEIGHT)
    assert sign.mask is None
    assert S.subject_sign(None) is None


def test_faces_replace_person_objects() -> None:
    info = SubjectInfo((obj("person", (0.1, 0.1, 0.3, 0.6)), obj("bicycle", (0.5, 0.5, 0.3, 0.3))))
    sign = S.subject_sign(info, persons=[(0.2, 0.1, 0.04, 0.04), (0.6, 0.1, 0.04, 0.04)])
    assert sign is not None
    assert sign.weights["person"] == pytest.approx(2 * 0.04)
    without = S.subject_sign(info)
    assert without is not None and without.weights["person"] == pytest.approx(np.sqrt(0.18))


def test_similarity() -> None:
    dog = S.subject_sign(named_subject("dog", (0.3, 0.3, 0.4, 0.4)))
    dog2 = S.subject_sign(named_subject("dog", (0.2, 0.3, 0.35, 0.35)))
    car = S.subject_sign(named_subject("car", (0.3, 0.3, 0.4, 0.4)))
    sim_same = S.subject_similarity(dog, dog2)
    assert sim_same is not None and sim_same >= 0.6
    assert S.subject_similarity(dog, car) == 0.0
    # Unnamed subjects compare by mask overlap.
    a = S.subject_sign(unnamed_subject((0.4, 0.5), 0.2))
    b = S.subject_sign(unnamed_subject((0.45, 0.5), 0.2))
    c = S.subject_sign(unnamed_subject((0.85, 0.2), 0.1))
    near, far = S.subject_similarity(a, b), S.subject_similarity(a, c)
    assert near is not None and near > 0.5
    assert far is not None and far < 0.1
    # Nothing known: no signal.
    assert S.subject_similarity(dog, S.subject_sign(SubjectInfo())) is None
    assert S.subject_similarity(dog, None) is None
    # A named thing against an unnamed subject: different.
    assert S.subject_similarity(dog, a) == 0.0


def test_object_box_name_and_area() -> None:
    o = ObjectBox(kind("cup"), (0.1, 0.2, 0.2, 0.5), 0.7)
    assert o.name == "cup" and o.area == pytest.approx(0.1)
