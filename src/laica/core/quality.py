"""Photo quality measurements for suggested rejects (feature 006, research R2 / R12).

Pure NumPy: a greyscale image (0–1) in, numbers out. One pass measures the exposure statistics
and a coarse sharpness map (``GRID`` tiles); the reasons are derived later from the stored numbers
(``laica.core.rejects``), so changing a limit never needs a new analysis. ``sharpness_mask`` gives
the fine per-pixel version of the same "sharp" for the overlay in the large view.

Sharpness of an area = Laplacian energy of the lightly smoothed image, divided by the area's
contrast (plus a floor): a dark but sharp scene is not "blurred" for being dark, and a flat,
noisy sky is not "sharp" for its noise. Values are relative to ``SHARP_REF`` (a typical sharp
photo ≈ 1); provisional until calibrated (contracts/suggestion-rules.md).
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

QUALITY_VERSION = 1
QUALITY_EDGE = 1600  # long edge of the analysed preview (research R1)
GRID_COLS, GRID_ROWS = 12, 8
TILES = GRID_COLS * GRID_ROWS
CONTRAST_FLOOR = 0.0025  # (0.05)²: flat areas (sky, noise) never count as sharp
SHARP_REF = 0.08  # tile score of a typical sharp photo: 233 of the user's samples, 2026-12-03 (T057 refines)
DETAIL_TILE = 0.20  # a tile with at least this relative sharpness has detail
BLACK_LEVEL = 6 / 255
WHITE_LEVEL = 250 / 255
MASK_SHARP = 0.35  # relative sharpness at which the mask starts (same scale as the tiles)

Grey = NDArray[np.float32]
_HEAD = struct.Struct("<H9f")


@dataclass(frozen=True)
class QualityMeasure:
    """data-model.md QualityMeasure.data, unpacked. ``tiles`` row by row, relative sharpness."""

    mean: float
    std: float
    p01: float
    p99: float
    black: float  # share of near-black pixels
    white: float  # share of near-white pixels
    peak: float  # 2nd-highest tile: one hot tile cannot make a blurred photo "sharp"
    median: float
    detail: float  # share of tiles with detail
    tiles: tuple[float, ...]
    version: int = QUALITY_VERSION

    def tile(self, col: int, row: int) -> float:
        return self.tiles[row * GRID_COLS + col]

    def area_max(self, box: tuple[float, float, float, float]) -> float:
        """The sharpest tile whose centre lies in ``box`` (x, y, w, h as fractions of the photo);
        for a box smaller than a tile, the tile under the box's centre."""
        x, y, w, h = box
        best: float | None = None
        for r in range(GRID_ROWS):
            cy = (r + 0.5) / GRID_ROWS
            if not y <= cy <= y + h:
                continue
            for c in range(GRID_COLS):
                cx = (c + 0.5) / GRID_COLS
                if x <= cx <= x + w:
                    v = self.tile(c, r)
                    best = v if best is None else max(best, v)
        if best is not None:
            return best
        c = max(0, min(GRID_COLS - 1, int((x + w / 2) * GRID_COLS)))
        r = max(0, min(GRID_ROWS - 1, int((y + h / 2) * GRID_ROWS)))
        return self.tile(c, r)

    def sharpest_box(self) -> tuple[float, float, float, float]:
        """The sharpest tile as a box (for the "Show why" overlay)."""
        i = int(np.argmax(self.tiles))
        r, c = divmod(i, GRID_COLS)
        return (c / GRID_COLS, r / GRID_ROWS, 1 / GRID_COLS, 1 / GRID_ROWS)


def _box_mean(a: NDArray[np.float64], r: int) -> NDArray[np.float64]:
    """Mean over a (2r+1)² window (edges replicated), via cumulative sums."""
    if r <= 0:
        return a
    k = 2 * r + 1
    c = np.cumsum(np.pad(a, ((r + 1, r), (0, 0)), mode="edge"), axis=0)
    out = (c[k:] - c[:-k]) / k
    c = np.cumsum(np.pad(out, ((0, 0), (r + 1, r)), mode="edge"), axis=1)
    return (c[:, k:] - c[:, :-k]) / k


def _laplacian_sq(g: NDArray[np.float64]) -> NDArray[np.float64]:
    """Squared Laplacian of the lightly smoothed image (same size; border rows / columns 0)."""
    s = _box_mean(g, 1)
    lap = np.zeros_like(s)
    lap[1:-1, 1:-1] = 4 * s[1:-1, 1:-1] - s[:-2, 1:-1] - s[2:, 1:-1] - s[1:-1, :-2] - s[1:-1, 2:]
    return lap * lap


def measure(grey: Grey) -> QualityMeasure:
    """Exposure statistics and the sharpness map of one photo (research R2)."""
    g = np.asarray(grey, dtype=np.float64)
    if g.ndim != 2 or g.shape[0] < GRID_ROWS * 4 or g.shape[1] < GRID_COLS * 4:
        raise ValueError(f"image too small for a quality measurement: {g.shape}")
    p01, p99 = (float(v) for v in np.percentile(g, (1, 99)))
    lap2 = _laplacian_sq(g)
    h, w = g.shape
    ys = np.linspace(0, h, GRID_ROWS + 1).astype(int)
    xs = np.linspace(0, w, GRID_COLS + 1).astype(int)
    scores: list[float] = []
    for r in range(GRID_ROWS):
        for c in range(GRID_COLS):
            tile = g[ys[r]:ys[r + 1], xs[c]:xs[c + 1]]
            energy = float(lap2[ys[r]:ys[r + 1], xs[c]:xs[c + 1]].mean())
            scores.append(energy / (float(tile.var()) + CONTRAST_FLOOR) / SHARP_REF)
    arr = np.array(scores)
    ordered = np.sort(arr)
    return QualityMeasure(
        mean=float(g.mean()), std=float(g.std()), p01=p01, p99=p99,
        black=float((g <= BLACK_LEVEL).mean()), white=float((g >= WHITE_LEVEL).mean()),
        peak=float(ordered[-2]), median=float(np.median(arr)), detail=float((arr >= DETAIL_TILE).mean()),
        tiles=tuple(float(v) for v in np.asarray(arr, dtype=np.float16)),
    )


def pack(m: QualityMeasure) -> bytes:
    """data-model.md QualityMeasure.data: version, 9 float32, 96 float16 (~200 bytes)."""
    head = _HEAD.pack(m.version, m.mean, m.std, m.p01, m.p99, m.black, m.white, m.peak, m.median, m.detail)
    return head + np.asarray(m.tiles, dtype="<f2").tobytes()


def unpack(data: bytes) -> QualityMeasure:
    if len(data) != _HEAD.size + TILES * 2:
        raise ValueError("not a quality measurement")
    version, mean, std, p01, p99, blk, wht, peak, median, detail = _HEAD.unpack_from(data)
    tiles = np.frombuffer(data, dtype="<f2", offset=_HEAD.size).astype(np.float64)
    return QualityMeasure(mean, std, p01, p99, blk, wht, peak, median, detail,
                          tuple(float(v) for v in tiles), version)


def sharpness_mask(grey: Grey) -> NDArray[np.uint8]:
    """Per-pixel "sharp" as an alpha mask 0–255 (research R12): the tiles' measure on a small
    window, with a soft ramp above ``MASK_SHARP``. Same size as ``grey``."""
    g = np.asarray(grey, dtype=np.float64)
    h, w = g.shape
    r = max(2, round(max(h, w) * 0.003))
    energy = _box_mean(_laplacian_sq(g), r)
    mean = _box_mean(g, r)
    var = np.maximum(_box_mean(g * g, r) - mean * mean, 0.0)
    rel = energy / (var + CONTRAST_FLOOR) / SHARP_REF
    alpha = np.clip((rel - MASK_SHARP) / MASK_SHARP, 0.0, 1.0)
    return (alpha * 255).astype(np.uint8)
