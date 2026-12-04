"""Photo quality measurements for suggested rejects (feature 006, research R2 / R12).

Pure NumPy: a greyscale image (0–1) in, numbers out. One pass measures the exposure statistics
and a sharpness map (``GRID`` tiles); the reasons are derived later from the stored numbers
(``laica.core.rejects``), so changing a limit never needs a new analysis. ``sharpness_mask`` gives
the per-pixel version of the same "sharp" for the overlay in the large view.

Sharpness is **edge acuity**, not edge strength (version 2, user feedback): at every clear edge
the slope seen at a fine scale is compared with the slope after more blurring. A focused edge is
steep and loses much of its slope when blurred further (ratio well above 1); an out-of-focus edge
is already soft and hardly changes (ratio near 1). The ratio does not depend on brightness or
contrast, so dark night scenes are judged like bright ones. The edge threshold follows the
photo's own noise level (high-ISO grain is not taken for detail and does not lower the result),
and edges next to bright lights on a dark background (bokeh discs, lamps, stars) are ignored —
they look crisp although they are out of focus. Tile scores are relative to ``R_SHARP`` (a
focused edge ≈ 1); a tile without usable edges is unknown (NaN), not "blurred".
"""

from __future__ import annotations

import math
import struct
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

QUALITY_VERSION = 2  # 2: edge acuity (v1 measured edge strength, misled by bokeh and contrast)
QUALITY_EDGE = 1600  # long edge of the analysed preview (research R1)
GRID_COLS, GRID_ROWS = 12, 8
TILES = GRID_COLS * GRID_ROWS
FINE_R = 1  # box radius of the fine scale; the coarse one is two 3×3 boxes at half size
R_SHARP = 2.6  # slope ratio of a focused edge: typical sharp photos of the user's samples (T057 refines)
EDGE_MIN = 0.003  # minimum coarse slope of an edge (per pixel, 0–1 scale)
EDGE_NOISE = 4.0  # … and at least this many times the slope of its flattest tenth (grain)
EDGE_MAX = 0.02  # … but never more (a photo without flat areas)
GRAIN_K = 1.5  # the grain's typical fine slope (× this) is taken out of every fine slope
EDGE_SHARE = 0.02  # a tile needs this share of edge pixels (and ≥ EDGE_PIXELS) to be judged
EDGE_PIXELS = 150
EDGE_PCT = 70  # the tile's score: this percentile of its edge ratios (its typical sharp edge)
STRUCTURE_STD = 0.04  # a tile with this much contrast has structure (something to be sharp)
LIGHT_HI, LIGHT_LO, LIGHT_R = 0.80, 0.12, 6  # a bright light next to darkness: ignored (bokeh)
CLIP = 0.97  # blown highlights: their edges are ignored too
BLACK_LEVEL = 6 / 255
WHITE_LEVEL = 250 / 255
MASK_FROM = 0.45  # relative sharpness at which the mask starts (tile scale)
FACE_EDGE = 2400  # long edge of the preview used to measure the focus of faces
FACE_EDGES = 50  # a face needs this many edge pixels to be judged

Grey = NDArray[np.float32]
F64 = NDArray[np.floating]  # float32 or float64
_HEAD = struct.Struct("<H9f")


@dataclass(frozen=True)
class QualityMeasure:
    """data-model.md QualityMeasure.data, unpacked. ``tiles`` row by row, relative sharpness
    (NaN: no usable edges in the tile); ``detail`` is the share of tiles with structure."""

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
                    if not math.isnan(v):
                        best = v if best is None else max(best, v)
        if best is not None:
            return best
        c = max(0, min(GRID_COLS - 1, int((x + w / 2) * GRID_COLS)))
        r = max(0, min(GRID_ROWS - 1, int((y + h / 2) * GRID_ROWS)))
        return self.tile(c, r)  # NaN: nothing to judge under the box

    def outside_max(self, box: tuple[float, float, float, float]) -> float:
        """The sharpest tile whose centre lies outside ``box`` (NaN: none with edges)."""
        x, y, w, h = box
        best = math.nan
        for r in range(GRID_ROWS):
            cy = (r + 0.5) / GRID_ROWS
            for c in range(GRID_COLS):
                cx = (c + 0.5) / GRID_COLS
                if x <= cx <= x + w and y <= cy <= y + h:
                    continue
                v = self.tile(c, r)
                if not math.isnan(v) and (math.isnan(best) or v > best):
                    best = v
        return best

    def sharpest_box(self) -> tuple[float, float, float, float]:
        """The sharpest tile as a box (for the "Show why" overlay)."""
        i = int(np.nanargmax(np.array(self.tiles))) if not all(math.isnan(t) for t in self.tiles) else 0
        r, c = divmod(i, GRID_COLS)
        return (c / GRID_COLS, r / GRID_ROWS, 1 / GRID_COLS, 1 / GRID_ROWS)


def _box_mean(a: F64, r: int) -> F64:
    """Mean over a (2r+1)² window (edges replicated), via cumulative sums."""
    if r <= 0:
        return a
    k = 2 * r + 1
    c = np.cumsum(np.pad(a, ((r + 1, r), (0, 0)), mode="edge"), axis=0)
    out = (c[k:] - c[:-k]) / k
    c = np.cumsum(np.pad(out, ((0, 0), (r + 1, r)), mode="edge"), axis=1)
    return (c[:, k:] - c[:, :-k]) / k


def _extreme(a: F64, r: int, fn: np.ufunc) -> F64:
    """Running max / min over a (2r+1)² window (separable shifts, edges replicated)."""
    out = a
    for axis in (0, 1):
        n = out.shape[axis]
        pad = [(0, 0), (0, 0)]
        pad[axis] = (r, r)
        p = np.pad(out, pad, mode="edge")
        acc = p[r:r + n] if axis == 0 else p[:, r:r + n]
        acc = acc.copy()
        for s in range(2 * r + 1):
            part = p[s:s + n] if axis == 0 else p[:, s:s + n]
            fn(acc, part, out=acc)
        out = acc
    return out


def _down(a: F64, f: int) -> F64:
    h, w = (a.shape[0] // f) * f, (a.shape[1] // f) * f
    return a[:h, :w].reshape(h // f, f, w // f, f).mean(axis=(1, 3))


def _up(a: NDArray[np.bool_], f: int, shape: tuple[int, ...]) -> NDArray[np.bool_]:
    big = np.repeat(np.repeat(a, f, axis=0), f, axis=1)
    out = np.zeros(shape, dtype=bool)
    out[:big.shape[0], :big.shape[1]] = big[:shape[0], :shape[1]]
    if big.shape[0] < shape[0]:
        out[big.shape[0]:, :big.shape[1]] = big[-1:, :shape[1]]
    if big.shape[1] < shape[1]:
        out[:, big.shape[1]:] = out[:, big.shape[1] - 1:big.shape[1]]
    return out


def _slope(a: F64) -> F64:
    """Gradient magnitude by central differences (borders 0)."""
    gx = np.zeros_like(a)
    gy = np.zeros_like(a)
    gx[:, 1:-1] = (a[:, 2:] - a[:, :-2]) / 2
    gy[1:-1, :] = (a[2:, :] - a[:-2, :]) / 2
    return np.hypot(gx, gy)


def _acuity(g: F64) -> tuple[F64, NDArray[np.bool_]]:
    """Per-pixel slope ratio fine / coarse, and which pixels are usable edges."""
    fine = _slope(_box_mean(g, FINE_R))
    # The coarse scale at half size (about 10 px of blur at full size): four times less work.
    half = _down(g, 2)
    coarse_half = _slope(_box_mean(_box_mean(half, 1), 1)) / 2  # per full-size pixel
    coarse = np.repeat(np.repeat(coarse_half, 2, axis=0), 2, axis=1)
    if coarse.shape != g.shape:
        coarse = np.pad(coarse, ((0, g.shape[0] - coarse.shape[0]), (0, g.shape[1] - coarse.shape[1])),
                        mode="edge")
    # The flattest tenth of the photo shows its grain: edges must stand clearly above it, and the
    # grain's share of the fine slope is taken out (grain must not make a soft edge look crisp).
    noise = float(np.percentile(coarse[::4, ::4], 10))
    threshold = min(EDGE_MAX, max(EDGE_MIN, EDGE_NOISE * noise))
    flat = coarse[::4, ::4] < threshold
    grain = float(np.median(fine[::4, ::4][flat])) if flat.any() else 0.0
    fine = np.sqrt(np.maximum(fine * fine - (GRAIN_K * grain) ** 2, 0.0))
    small = _down(g, 4)  # bright lights next to darkness and blown highlights, at ¼ size
    lights = (_extreme(small, max(1, LIGHT_R // 4), np.maximum) >= LIGHT_HI) & \
             (_extreme(small, max(1, LIGHT_R // 4), np.minimum) <= LIGHT_LO)
    clipped = _extreme(small, 1, np.maximum) >= CLIP
    ignore = _up(lights | clipped, 4, g.shape)
    edges = (coarse >= threshold) & ~ignore
    ratio = np.divide(fine, coarse, out=np.zeros_like(fine), where=coarse > 0)
    return ratio, edges


def measure(grey: Grey) -> QualityMeasure:
    """Exposure statistics and the sharpness map of one photo (research R2)."""
    g = np.asarray(grey, dtype=np.float32)
    if g.ndim != 2 or g.shape[0] < GRID_ROWS * 4 or g.shape[1] < GRID_COLS * 4:
        raise ValueError(f"image too small for a quality measurement: {g.shape}")
    p01, p99 = (float(v) for v in np.percentile(g, (1, 99)))
    ratio, edges = _acuity(g)
    h, w = g.shape
    ys = np.linspace(0, h, GRID_ROWS + 1).astype(int)
    xs = np.linspace(0, w, GRID_COLS + 1).astype(int)
    scores: list[float] = []
    structured = 0
    for r in range(GRID_ROWS):
        for c in range(GRID_COLS):
            sl = (slice(ys[r], ys[r + 1]), slice(xs[c], xs[c + 1]))
            tile_edges = edges[sl]
            n = int(tile_edges.sum())
            has_structure = float(g[sl].std()) >= STRUCTURE_STD
            structured += has_structure
            if n >= max(EDGE_PIXELS, EDGE_SHARE * tile_edges.size):
                rv = float(np.percentile(ratio[sl][tile_edges], EDGE_PCT))
                scores.append(min(1.5, max(0.0, (rv - 1.0) / (R_SHARP - 1.0))))
            elif has_structure:
                scores.append(0.0)  # contrast, but no edge at all: soft
            else:
                scores.append(math.nan)  # flat (sky, darkness): nothing to judge
    arr = np.array(scores)
    known = np.sort(arr[~np.isnan(arr)])
    peak = float(known[-2]) if len(known) >= 2 else (float(known[-1]) if len(known) else 0.0)
    return QualityMeasure(
        mean=float(g.mean()), std=float(g.std()), p01=p01, p99=p99,
        black=float((g <= BLACK_LEVEL).mean()), white=float((g >= WHITE_LEVEL).mean()),
        peak=peak, median=float(np.median(known)) if len(known) else 0.0, detail=structured / TILES,
        tiles=tuple(float(v) for v in np.asarray(arr, dtype=np.float16)),
    )


def pack(m: QualityMeasure) -> bytes:
    """data-model.md QualityMeasure.data: version, 9 float32, 96 float16 (~230 bytes)."""
    head = _HEAD.pack(m.version, m.mean, m.std, m.p01, m.p99, m.black, m.white, m.peak, m.median, m.detail)
    return head + np.asarray(m.tiles, dtype="<f2").tobytes()


def unpack(data: bytes) -> QualityMeasure:
    if len(data) != _HEAD.size + TILES * 2:
        raise ValueError("not a quality measurement of this version")
    version, mean, std, p01, p99, blk, wht, peak, median, detail = _HEAD.unpack_from(data)
    tiles = np.frombuffer(data, dtype="<f2", offset=_HEAD.size).astype(np.float64)
    return QualityMeasure(mean, std, p01, p99, blk, wht, peak, median, detail,
                          tuple(float(v) for v in tiles), version)


def _region_focus(g: Grey, box: tuple[float, float, float, float],
                  mask: NDArray[np.bool_] | None = None) -> float:
    """Focus of one region: the 90th percentile of the edge acuity inside the box (10 % margin),
    only where ``mask`` (full-image size) is set; NaN with too few edges."""
    h, w = g.shape
    x, y, bw, bh = box
    x0, y0 = max(0, int((x - 0.1 * bw) * w)), max(0, int((y - 0.1 * bh) * h))
    x1, y1 = min(w, int((x + 1.1 * bw) * w)), min(h, int((y + 1.1 * bh) * h))
    crop = g[y0:y1, x0:x1]
    if crop.shape[0] < 24 or crop.shape[1] < 24:
        return math.nan
    ratio, edges = _acuity(crop)
    if mask is not None:
        edges = edges & mask[y0:y1, x0:x1]
    values = ratio[edges]
    if values.size < FACE_EDGES:
        return math.nan
    return float((np.percentile(values, 90) - 1.0) / (R_SHARP - 1.0))


def face_focus(grey: Grey, boxes: list[tuple[float, float, float, float]]) -> list[float]:
    """Focus of each face, measured on the face itself (a margin of 10 % around its box) at the
    higher ``FACE_EDGE`` resolution: the 90th percentile of its edge acuity, relative to a focused
    edge (≈ 1). NaN when the face has too few edges to judge. Used to confirm "Subject out of
    focus" — the coarse tiles mix a small face with its background."""
    g = np.asarray(grey, dtype=np.float32)
    return [_region_focus(g, b) for b in boxes]


def subject_focus(grey: Grey, box: tuple[float, float, float, float],
                  mask: NDArray[np.bool_] | None) -> float:
    """Focus of a main subject (feature 007, rule 6b), like ``face_focus`` but only on the
    subject's own pixels: ``mask`` is a boolean grid over the whole photo (any resolution, e.g.
    32 × 32), upscaled to the image. NaN when the subject has too few edges to judge."""
    g = np.asarray(grey, dtype=np.float32)
    full = None
    if mask is not None:
        h, w = g.shape
        mh, mw = mask.shape
        rows = np.minimum((np.arange(h) * mh) // max(h, 1), mh - 1)
        cols = np.minimum((np.arange(w) * mw) // max(w, 1), mw - 1)
        full = mask[rows[:, None], cols[None, :]]
    return _region_focus(g, box, full)


def sharpness_mask(grey: Grey) -> NDArray[np.uint8]:
    """Per-pixel "sharp" as an alpha mask 0–255 (research R12): the focused edges (same acuity as
    the tiles), slightly widened so they are visible. Same size as ``grey``."""
    g = np.asarray(grey, dtype=np.float32)
    ratio, edges = _acuity(g)
    rel = (ratio - 1.0) / (R_SHARP - 1.0)
    alpha = np.where(edges, np.clip((rel - MASK_FROM) / (1.0 - MASK_FROM), 0.0, 1.0), 0.0)
    alpha = _extreme(alpha, 1, np.maximum)
    return (alpha * 255).astype(np.uint8)
