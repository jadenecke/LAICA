"""Quality measurements (feature 006, T003 / T032): exposure statistics, the sharpness map, the
per-pixel sharpness mask, packing."""

from __future__ import annotations

import numpy as np
import pytest

from laica.core import quality as Q
from tests.helpers import quality_images as q

FACE = (0.42, 0.35, 0.15, 0.2)


def test_exposure_statistics() -> None:
    b, w = Q.measure(q.black()), Q.measure(q.white())
    assert b.black > 0.98 and b.p99 < 0.05 and b.white == 0
    assert w.white > 0.98 and w.p01 > 0.95 and w.black == 0
    mid = Q.measure(np.full((800, 1200), 0.5, dtype=np.float32))
    assert abs(mid.mean - 0.5) < 1e-6 and mid.std < 1e-6


def test_sharpness_map_separates_sharp_and_blurred() -> None:
    sharp = Q.measure(q.sharp_texture())
    soft = Q.measure(q.blurred(q.sharp_texture(), 8))
    assert sharp.peak > 0.7 and sharp.detail > 0.9  # detail: share of tiles with structure
    assert soft.peak < 0.2


def test_soft_area_is_found_by_the_tiles() -> None:
    m = Q.measure(q.soft_area(q.sharp_texture(), (0.4, 0.3, 0.2, 0.3)))
    assert m.peak > 0.7
    assert m.area_max(FACE) < 0.1  # the soft region
    assert m.area_max((0.05, 0.05, 0.2, 0.2)) > 0.7  # elsewhere sharp
    assert m.area_max((0.45, 0.4, 0.03, 0.03)) < 0.1  # smaller than a tile: the tile under it


def test_dark_but_sharp_is_not_blurred() -> None:
    assert Q.measure(q.dark_but_sharp()).peak > 0.3


def test_one_hot_tile_does_not_make_a_photo_sharp() -> None:
    img = q.blurred(q.sharp_texture(), 8)
    img[20:120, 20:120] = q.sharp_texture()[20:120, 20:120]  # one small sharp spot in one tile
    m = Q.measure(img)
    assert max(m.tiles) > 0.3 and m.peak < 0.15


def test_pack_round_trip() -> None:
    m = Q.measure(q.night_sky())
    back = Q.unpack(Q.pack(m))
    assert back.version == Q.QUALITY_VERSION
    assert back.mean == pytest.approx(m.mean, rel=1e-6)
    assert np.allclose(back.tiles, m.tiles, rtol=1e-3, atol=1e-4, equal_nan=True)
    with pytest.raises(ValueError):
        Q.unpack(b"nope")


def test_measure_is_deterministic_and_rejects_tiny_images() -> None:
    img = q.sharp_texture()
    assert Q.measure(img) == Q.measure(img.copy())
    with pytest.raises(ValueError):
        Q.measure(np.zeros((10, 10), dtype=np.float32))


# -- sharpness mask (US6, T032) ---------------------------------------------------------------


def test_mask_marks_the_sharp_subject_only() -> None:
    img = q.sharp_area(q.sharp_texture(), (0.4, 0.3, 0.2, 0.3))
    mask = Q.sharpness_mask(img)
    assert mask.shape == img.shape and mask.dtype == np.uint8
    h, w = img.shape
    inside = mask[int(0.35 * h):int(0.55 * h), int(0.45 * w):int(0.55 * w)]
    outside = mask[int(0.05 * h):int(0.2 * h), int(0.05 * w):int(0.3 * w)]
    assert inside.mean() > 100 and outside.mean() < 10  # focused edges are marked, blur is not


def test_mask_of_nothing_sharp_is_empty_and_dark_detail_counts() -> None:
    assert Q.sharpness_mask(q.blurred(q.sharp_texture(), 8)).mean() < 2
    assert Q.sharpness_mask(q.black()).mean() < 2
    assert Q.sharpness_mask(q.dark_but_sharp()).mean() > 30


def test_grain_does_not_lower_sharpness() -> None:
    """High-ISO grain is not taken for detail and does not make a sharp photo look soft."""
    rng = np.random.default_rng(0)
    sharp = q.sharp_texture()
    grainy = np.clip(sharp + rng.normal(0, 0.04, sharp.shape), 0, 1).astype(np.float32)
    assert Q.measure(grainy).peak >= 0.9 * Q.measure(sharp).peak
    soft_grainy = np.clip(q.blurred(sharp, 8) + rng.normal(0, 0.04, sharp.shape), 0, 1).astype(np.float32)
    assert Q.measure(soft_grainy).peak < 0.35  # grain on a blurred photo does not make it sharp


def test_contrast_does_not_decide() -> None:
    """The same scene dim and bright: about the same sharpness (edge acuity, not edge strength)."""
    bright, dim = Q.measure(q.sharp_texture()), Q.measure(q.sharp_texture(level=0.1, contrast=0.08))
    assert abs(bright.peak - dim.peak) < 0.25 * bright.peak


def test_bokeh_lights_are_not_sharp() -> None:
    """Crisp-edged discs of light on a dark, blurred background do not count as focused."""
    img = q.blurred(q.sharp_texture(level=0.08, contrast=0.06), 8)
    yy, xx = np.mgrid[0:img.shape[0], 0:img.shape[1]]
    for cx, cy in ((300, 300), (800, 500), (1200, 300), (500, 800), (1300, 800)):
        img[(xx - cx) ** 2 + (yy - cy) ** 2 < 60 ** 2] = 0.9
    m = Q.measure(img.astype(np.float32))
    assert m.peak < 0.35
    assert Q.sharpness_mask(img.astype(np.float32)).mean() < 2


# --- feature 007: focus measured on a main subject (T015) -------------------------------------


def test_subject_focus_on_the_subject_only() -> None:
    import math

    from laica.core.quality import subject_focus
    from tests.helpers.subject_infos import disc_photo

    sharp, box, inside = disc_photo(sharp_subject=True)
    soft, box2, inside2 = disc_photo(sharp_subject=False)
    f_sharp = subject_focus(sharp, box, inside)
    f_soft = subject_focus(soft, box2, inside2)
    assert f_sharp > 0.5
    assert f_soft < 0.3
    # Without the mask the soft disc's box also holds sharp background: higher than masked.
    assert subject_focus(soft, box2, None) > f_soft
    # A coarse 32 × 32 mask works too.
    grid = inside[:: inside.shape[0] // 32 + 1, :: inside.shape[1] // 32 + 1]
    assert subject_focus(soft, box2, grid) < 0.35
    # Too few edges: no judgement.
    flat = np.full_like(sharp, 0.5)
    assert math.isnan(subject_focus(flat, box, inside))
