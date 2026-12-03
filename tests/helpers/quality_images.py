"""Synthetic test photos for feature 006 (suggested rejects): failed and good frames.

Every image is a greyscale NumPy array in 0–1 at 1600 × 1067 (``grey``) and can be turned into
a Pillow RGB image (``to_pil``). Deterministic (fixed seeds).
"""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray
from PIL import Image

W, H = 1600, 1067
Grey = NDArray[np.float32]


def _rng(seed: int) -> np.random.Generator:
    return np.random.default_rng(seed)


def _box_blur(a: Grey, r: int) -> Grey:
    """Separable box blur of radius ``r`` (repeated three times ≈ Gaussian)."""
    if r <= 0:
        return a
    out = a.astype(np.float64)
    for _ in range(3):
        for axis in (0, 1):
            pad = [(0, 0), (0, 0)]
            pad[axis] = (r + 1, r)
            c = np.cumsum(np.pad(out, pad, mode="edge"), axis=axis)
            hi = np.take(c, np.arange(2 * r + 1, c.shape[axis]), axis=axis)
            lo = np.take(c, np.arange(0, c.shape[axis] - 2 * r - 1), axis=axis)
            out = (hi - lo) / (2 * r + 1)
    return out.astype(np.float32)


def sharp_texture(seed: int = 1, w: int = W, h: int = H, level: float = 0.5, contrast: float = 0.35) -> Grey:
    """A detailed scene: random edges and dots at several scales (sharp everywhere)."""
    rng = _rng(seed)
    img = np.full((h, w), level, dtype=np.float32)
    for size in (64, 24, 8, 3):
        cells = rng.random(((h + size - 1) // size, (w + size - 1) // size)).astype(np.float32) - 0.5
        layer = np.kron(cells, np.ones((size, size), dtype=np.float32))[:h, :w]
        img += layer * contrast * (0.6 if size > 8 else 1.0)
    img += rng.normal(0, 0.01, (h, w)).astype(np.float32)
    return np.clip(img, 0, 1)


def blurred(img: Grey, radius: int = 8) -> Grey:
    """Camera shake / missed focus everywhere."""
    return np.clip(_box_blur(img, radius), 0, 1)


def soft_area(img: Grey, box: tuple[float, float, float, float], radius: int = 8) -> Grey:
    """``img`` with one region (x, y, w, h as fractions) out of focus."""
    h, w = img.shape
    x, y, bw, bh = box
    x0, y0 = int(x * w), int(y * h)
    x1, y1 = int((x + bw) * w), int((y + bh) * h)
    out = img.copy()
    out[y0:y1, x0:x1] = _box_blur(img, radius)[y0:y1, x0:x1]
    return out


def sharp_area(img: Grey, box: tuple[float, float, float, float], radius: int = 8) -> Grey:
    """``img`` blurred everywhere except one region (a sharp subject on a soft background)."""
    h, w = img.shape
    x, y, bw, bh = box
    x0, y0 = int(x * w), int(y * h)
    x1, y1 = int((x + bw) * w), int((y + bh) * h)
    out = _box_blur(img, radius)
    out[y0:y1, x0:x1] = img[y0:y1, x0:x1]
    return out


def black(seed: int = 2) -> Grey:
    """Lens cap on: black with a little sensor noise."""
    return np.clip(_rng(seed).normal(0.005, 0.003, (H, W)), 0, 1).astype(np.float32)


def white(seed: int = 3) -> Grey:
    return np.clip(_rng(seed).normal(0.995, 0.003, (H, W)), 0, 1).astype(np.float32)


def night_sky(seed: int = 4) -> Grey:
    """Black sky with stars and a dark, detailed horizon: not a black frame."""
    rng = _rng(seed)
    img = np.clip(rng.normal(0.02, 0.004, (H, W)), 0, 1).astype(np.float32)
    ys, xs = rng.integers(0, int(H * 0.7), 400), rng.integers(0, W, 400)
    img[ys, xs] = rng.uniform(0.6, 1.0, 400)
    land = sharp_texture(seed, W, H - int(H * 0.75), level=0.12, contrast=0.15)
    img[int(H * 0.75):, :] = land
    return img


def low_key_portrait(seed: int = 5) -> Grey:
    """Mostly dark, with a sharp, moderately lit subject in the middle."""
    img = np.full((H, W), 0.03, dtype=np.float32)
    sub = sharp_texture(seed, W // 3, H // 2, level=0.35, contrast=0.4)
    img[H // 4:H // 4 + sub.shape[0], W // 3:W // 3 + sub.shape[1]] = sub
    return img


def pocket_shot(seed: int = 6) -> Grey:
    """Inside a bag: dark grey, almost no contrast, no edges."""
    rng = _rng(seed)
    base = np.full((H, W), 0.18, dtype=np.float32) + rng.normal(0, 0.004, (H, W)).astype(np.float32)
    return blurred(np.clip(base, 0, 1), 20)


def dark_but_sharp(seed: int = 7) -> Grey:
    """A dim but sharp scene (underexposed by ~2 stops): must not look blurred."""
    return sharp_texture(seed, level=0.12, contrast=0.09)


def exposure_frames(seed: int = 8) -> tuple[Grey, Grey, Grey]:
    """A bracket: −2 EV (dark), 0 EV, +2 EV (bright) versions of one scene."""
    base = sharp_texture(seed)
    return np.clip(base * 0.25, 0, 1), base, np.clip(base * 4.0, 0, 1)


def to_pil(img: Grey) -> Image.Image:
    return Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8), "L").convert("RGB")
