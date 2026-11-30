"""Visual similarity of photos for grouping (feature 003, research G1, contracts/grouping-rules.md).

A ``Descriptor`` summarises a photo's look in about 330 bytes, computed from the cached 512 px
thumbnail on the CPU with NumPy:

* ``phash``: a 64-bit DCT perceptual hash of the 32×32 luminance image (layout, structure);
* ``grid``: the mean Lab colour of an 8×8 grid (where which colour is), quantised to bytes;
* ``hist``: an HSV histogram with 8×4×4 bins (which colours, independent of position).

``similarity(a, b)`` combines the three into a score in 0–1. No Qt, no model, no network.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import cache

import numpy as np
from numpy.typing import NDArray
from PIL import Image

DESCRIPTOR_VERSION = 1

W_PHASH = 0.40
W_GRID = 0.35
W_HIST = 0.25
GRID_SCALE = 40.0  # mean ΔE (CIE76) over the grid cells at which the colour-layout part is 1/e

GRID_CELLS = 8
GRID_BYTES = GRID_CELLS * GRID_CELLS * 3
HIST_BINS = (8, 4, 4)
HIST_BYTES = HIST_BINS[0] * HIST_BINS[1] * HIST_BINS[2]

_TRANSPOSE: dict[int, tuple[Image.Transpose, ...]] = {
    2: (Image.Transpose.FLIP_LEFT_RIGHT,),
    3: (Image.Transpose.ROTATE_180,),
    4: (Image.Transpose.FLIP_TOP_BOTTOM,),
    5: (Image.Transpose.TRANSPOSE,),
    6: (Image.Transpose.ROTATE_270,),
    7: (Image.Transpose.TRANSVERSE,),
    8: (Image.Transpose.ROTATE_90,),
}


@dataclass(frozen=True)
class Descriptor:
    """data-model.md Descriptor: ``phash`` 64-bit, ``grid`` 192 bytes, ``hist`` 128 bytes."""

    phash: int
    grid: bytes
    hist: bytes
    version: int = DESCRIPTOR_VERSION

    def __post_init__(self) -> None:
        if not 0 <= self.phash < 2**64:
            raise ValueError("phash must be an unsigned 64-bit value")
        if len(self.grid) != GRID_BYTES or len(self.hist) != HIST_BYTES:
            raise ValueError("descriptor parts have the wrong size")

    # -- serialisation -------------------------------------------------------------------

    def to_bytes(self) -> bytes:
        return self.version.to_bytes(2, "big") + self.phash.to_bytes(8, "big") + self.grid + self.hist

    @classmethod
    def from_bytes(cls, data: bytes) -> Descriptor:
        if len(data) != 10 + GRID_BYTES + HIST_BYTES:
            raise ValueError("not a descriptor")
        version = int.from_bytes(data[:2], "big")
        phash = int.from_bytes(data[2:10], "big")
        return cls(phash, bytes(data[10:10 + GRID_BYTES]), bytes(data[10 + GRID_BYTES:]), version)

    @property
    def phash_signed(self) -> int:
        """The hash as a signed 64-bit value (SQLite INTEGER)."""
        return self.phash - 2**64 if self.phash >= 2**63 else self.phash

    @staticmethod
    def unsigned(value: int) -> int:
        return value + 2**64 if value < 0 else value


# --------------------------------------------------------------------------------------------
# Computing descriptors
# --------------------------------------------------------------------------------------------


@cache
def _dct_matrix(n: int) -> NDArray[np.float64]:
    k = np.arange(n)[:, None]
    i = np.arange(n)[None, :]
    m = np.cos(np.pi * (2 * i + 1) * k / (2 * n)) * math.sqrt(2.0 / n)
    m[0, :] = math.sqrt(1.0 / n)
    return m


def _phash(img: Image.Image) -> int:
    lum = np.asarray(img.convert("L").resize((32, 32), Image.Resampling.BOX), dtype=np.float64)
    d = _dct_matrix(32)
    coeffs = d @ lum @ d.T
    low = coeffs[:8, :8].flatten()
    median = float(np.median(low[1:]))  # the DC term only carries brightness
    bits = low > median
    value = 0
    for b in bits:
        value = (value << 1) | int(b)
    return value


def _srgb_to_lab(rgb: NDArray[np.float64]) -> NDArray[np.float64]:
    """sRGB (0–255) to CIE Lab (D65)."""
    c = rgb / 255.0
    lin = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    m = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]])
    xyz = lin @ m.T / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    lab_l = 116 * f[..., 1] - 16
    lab_a = 500 * (f[..., 0] - f[..., 1])
    lab_b = 200 * (f[..., 1] - f[..., 2])
    return np.stack([lab_l, lab_a, lab_b], axis=-1)


def _grid(img: Image.Image) -> bytes:
    small = np.asarray(img.resize((GRID_CELLS, GRID_CELLS), Image.Resampling.BOX), dtype=np.float64)
    lab = _srgb_to_lab(small)
    q = np.empty_like(lab)
    q[..., 0] = lab[..., 0] * 2.55  # L 0–100 → 0–255
    q[..., 1:] = lab[..., 1:] + 128  # a, b −128…127 → 0–255
    return bytes(np.clip(np.rint(q), 0, 255).astype(np.uint8).flatten())


def _hist(img: Image.Image) -> bytes:
    hsv = np.asarray(img.resize((64, 64), Image.Resampling.BOX).convert("HSV"), dtype=np.int32)
    hb, sb, vb = HIST_BINS
    idx = (hsv[..., 0] * hb // 256) * (sb * vb) + (hsv[..., 1] * sb // 256) * vb + hsv[..., 2] * vb // 256
    counts = np.bincount(idx.flatten(), minlength=HIST_BYTES).astype(np.float64)
    q = np.rint(counts / counts.max() * 255) if counts.max() > 0 else counts
    return bytes(q.astype(np.uint8))


def compute_descriptor(img: Image.Image, orientation: int = 1) -> Descriptor:
    """The descriptor of ``img``; ``orientation`` (EXIF 1–8) is applied first.

    Cached thumbnails are already upright (orientation 1).
    """
    for op in _TRANSPOSE.get(orientation, ()):
        img = img.transpose(op)
    rgb = img.convert("RGB")
    return Descriptor(_phash(rgb), _grid(rgb), _hist(rgb))


# --------------------------------------------------------------------------------------------
# Comparing descriptors
# --------------------------------------------------------------------------------------------


def _grid_lab(d: Descriptor) -> NDArray[np.float64]:
    q = np.frombuffer(d.grid, dtype=np.uint8).astype(np.float64).reshape(GRID_CELLS * GRID_CELLS, 3)
    lab = np.empty_like(q)
    lab[:, 0] = q[:, 0] / 2.55
    lab[:, 1:] = q[:, 1:] - 128
    return lab


def _hist_norm(d: Descriptor) -> NDArray[np.float64]:
    h = np.frombuffer(d.hist, dtype=np.uint8).astype(np.float64)
    total = h.sum()
    return h / total if total > 0 else h


def similarity(a: Descriptor, b: Descriptor) -> float:
    """Score in 0–1; symmetric; 1 for identical descriptors (contracts/grouping-rules.md).

    ``0.40·(1 − hamming/64) + 0.35·exp(−mean ΔE of the grid / 40) + 0.25·Σ min(hist_a, hist_b)``.
    """
    if a == b:
        return 1.0
    hamming = (a.phash ^ b.phash).bit_count()
    p = 1.0 - hamming / 64.0
    delta_e = float(np.mean(np.linalg.norm(_grid_lab(a) - _grid_lab(b), axis=1)))
    g = math.exp(-delta_e / GRID_SCALE)
    h = float(np.minimum(_hist_norm(a), _hist_norm(b)).sum())
    return max(0.0, min(1.0, W_PHASH * p + W_GRID * g + W_HIST * h))
