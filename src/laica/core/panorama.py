"""How far one photo's content moved against the previous one (feature 004, research T6).

Phase correlation of two greyscale thumbnails (Hann window, NumPy FFT, normalised cross-power
spectrum): the peak of the inverse transform sits at the translation between them. Robust to
exposure differences, deterministic, about a millisecond for 256 px images on the CPU.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray
from PIL import Image

EDGE = 256  # thumbnails are reduced to this longest edge


@dataclass(frozen=True)
class Shift:
    """``dx`` / ``dy``: fractions of the frame the content moved from a to b (right / down
    positive); ``peak``: correlation strength (0–1, higher = clearer)."""

    dx: float
    dy: float
    peak: float


def to_grey(img: Image.Image, edge: int = EDGE) -> NDArray[np.float32]:
    """A greyscale array of ``img`` with its longest edge at most ``edge``."""
    g = img.convert("L")
    if max(g.size) > edge:
        g = g.copy()
        g.thumbnail((edge, edge), Image.Resampling.BILINEAR)
    return np.asarray(g, dtype=np.float32)


def measure_shift(a: NDArray[np.float32], b: NDArray[np.float32]) -> Shift:
    h, w = min(a.shape[0], b.shape[0]), min(a.shape[1], b.shape[1])
    if h < 8 or w < 8:
        return Shift(0.0, 0.0, 0.0)
    a, b = a[:h, :w], b[:h, :w]
    window = np.outer(np.hanning(h), np.hanning(w)).astype(np.float32)
    fa = np.fft.rfft2((a - a.mean()) * window)
    fb = np.fft.rfft2((b - b.mean()) * window)
    cross = fa * np.conj(fb)
    cross /= np.abs(cross) + 1e-9
    corr = np.fft.irfft2(cross, s=(h, w))
    y, x = np.unravel_index(int(np.argmax(corr)), corr.shape)
    peak = float(corr[y, x])
    # The peak sits at a's offset against b; the content moved the other way.
    sy = y - h if y > h // 2 else y
    sx = x - w if x > w // 2 else x
    return Shift(-sx / w if sx else 0.0, -sy / h if sy else 0.0, max(0.0, peak))
