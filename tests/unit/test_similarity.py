"""Visual similarity descriptors (feature 003, T010, contracts/grouping-rules.md)."""

from __future__ import annotations

import itertools

import pytest
from PIL import Image

from laica.core.grouping import S_ANCHOR, S_BURST, S_NEAR
from laica.core.similarity import (
    GRID_BYTES,
    HIST_BYTES,
    Descriptor,
    compute_descriptor,
    similarity,
)
from tests.helpers import scenes


def test_descriptor_is_deterministic_and_sized() -> None:
    img = scenes.scene("bird", 1)
    a, b = compute_descriptor(img), compute_descriptor(img.copy())
    assert a == b
    assert 0 <= a.phash < 2**64
    assert len(a.grid) == GRID_BYTES == 192
    assert len(a.hist) == HIST_BYTES == 128


def test_orientation_is_applied() -> None:
    img = scenes.scene("city", 2)
    rotated = img.transpose(Image.Transpose.ROTATE_90)  # as stored with EXIF orientation 6
    assert compute_descriptor(rotated, orientation=6) == compute_descriptor(img)
    assert compute_descriptor(rotated) != compute_descriptor(img)


def test_similarity_is_symmetric_and_one_for_identical() -> None:
    a = compute_descriptor(scenes.scene("forest", 3))
    b = compute_descriptor(scenes.scene("water", 4))
    assert similarity(a, a) == 1.0
    assert similarity(a, b) == pytest.approx(similarity(b, a))
    assert 0.0 <= similarity(a, b) <= 1.0


@pytest.mark.parametrize("seed", range(4))
def test_burst_frames_are_alike(seed: int) -> None:
    frames = [compute_descriptor(f) for f in scenes.burst(12, seed=seed)]
    for a, b in itertools.pairwise(frames):
        assert similarity(a, b) >= S_BURST
    assert min(similarity(frames[0], f) for f in frames) >= S_ANCHOR


def test_different_scenes_are_not_alike() -> None:
    ds = [compute_descriptor(scenes.scene(k, s)) for k in scenes.KINDS for s in range(2)]
    for a, b in itertools.combinations(ds, 2):
        assert similarity(a, b) < S_BURST  # not joined even when shot seconds apart


def test_slow_pan_neighbours_alike_but_drift_from_the_start() -> None:
    frames = [compute_descriptor(f) for f in scenes.pan(30, step=10)]
    for a, b in itertools.pairwise(frames):
        assert similarity(a, b) >= S_NEAR
    assert similarity(frames[0], frames[-1]) < S_ANCHOR


def test_serialisation_round_trips() -> None:
    d = compute_descriptor(scenes.scene("sunset", 5))
    assert Descriptor.from_bytes(d.to_bytes()) == d
    assert Descriptor.unsigned(d.phash_signed) == d.phash
    with pytest.raises(ValueError):
        Descriptor.from_bytes(b"short")
