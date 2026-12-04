"""Main subject and named objects of a photo (feature 007, research R4 / R7).

Pure NumPy: the model wrapper (``laica.imaging.subject_models``) turns a preview into raw object
boxes and a saliency map; everything decided from them lives here, so the rules are tested with
synthetic values. Boxes are ``(x, y, w, h)`` as fractions of the oriented photo, as for faces.

- ``filter_objects``: the objects worth showing (contracts/subject-rules.md §1).
- ``choose_subject``: the main subject — the salient region, named when an object matches it,
  or "no clear subject" (§2).
- ``pack`` / ``unpack``: the catalog blob (``item_subjects.data``).
- ``subject_sign`` / ``subject_similarity``: the grouping signal (§4).
"""

from __future__ import annotations

import math
import struct
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray

SUBJECTS_VERSION = 1

# contracts/subject-rules.md §1
SHOW_CONFIDENCE = 0.45
MIN_OBJECT_WIDTH = 0.03
MAX_OBJECTS = 40
# §2
MASK_N = 32  # stored mask: MASK_N × MASK_N cells over the whole photo
SALIENT = 0.5
AREA_MIN = 0.01
AREA_MAX = 0.60
CONTRAST_MIN = 0.35
BORDER_MAX = 0.50
OBJECT_SUBJECT_MIN = 0.08
NAME_INSIDE = 0.5  # share of an object's box inside the subject's box …
NAME_IOU = 0.4  # … or this IoU, for the object to name the subject

# The 80 everyday kinds the detector knows (COCO order; readable names, shown in the help).
OBJECT_NAMES: tuple[str, ...] = (
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck", "boat",
    "traffic light", "fire hydrant", "stop sign", "parking meter", "bench", "bird", "cat", "dog",
    "horse", "sheep", "cow", "elephant", "bear", "zebra", "giraffe", "backpack", "umbrella",
    "handbag", "tie", "suitcase", "frisbee", "skis", "snowboard", "ball", "kite", "baseball bat",
    "baseball glove", "skateboard", "surfboard", "tennis racket", "bottle", "wine glass", "cup",
    "fork", "knife", "spoon", "bowl", "banana", "apple", "sandwich", "orange", "broccoli",
    "carrot", "hot dog", "pizza", "donut", "cake", "chair", "couch", "potted plant", "bed",
    "dining table", "toilet", "tv", "laptop", "mouse", "remote", "keyboard", "phone",
    "microwave", "oven", "toaster", "sink", "refrigerator", "book", "clock", "vase", "scissors",
    "teddy bear", "hair dryer", "toothbrush",
)
PERSON = 0
TOKEN = "obj:"

Box = tuple[float, float, float, float]
Saliency = NDArray[np.floating]

_HEAD = struct.Struct("<BB6eB")  # version, flags, area, contrast, box, name
_OBJ = struct.Struct("<Be4e")  # kind, confidence, box
_CLEAR, _NAMED, _FROM_OBJECT = 1, 2, 4
_MASK_BYTES = MASK_N * MASK_N // 8


@dataclass(frozen=True)
class ObjectBox:
    """data-model.md ObjectBox."""

    kind: int
    box: Box
    confidence: float

    @property
    def name(self) -> str:
        return OBJECT_NAMES[self.kind]

    @property
    def area(self) -> float:
        return self.box[2] * self.box[3]


@dataclass(frozen=True)
class SubjectInfo:
    """data-model.md SubjectInfo. ``mask`` covers the whole photo (``MASK_N``² bits, row by row)."""

    objects: tuple[ObjectBox, ...] = ()
    clear: bool = False
    box: Box | None = None
    mask: bytes | None = None
    area: float = 0.0
    contrast: float = 0.0
    name: int | None = None
    from_object: bool = False
    version: int = field(default=SUBJECTS_VERSION, compare=False)

    @property
    def subject_name(self) -> str | None:
        return OBJECT_NAMES[self.name] if self.name is not None else None

    def tokens(self) -> frozenset[str]:
        """Presence tokens for the filter (contracts/subject-rules.md §5)."""
        return frozenset(TOKEN + o.name for o in self.objects)

    def counts(self) -> dict[str, int]:
        """Shown objects per name, most frequent first (sidebar)."""
        out: dict[str, int] = {}
        for o in self.objects:
            out[o.name] = out.get(o.name, 0) + 1
        return dict(sorted(out.items(), key=lambda kv: (-kv[1], kv[0])))

    @property
    def known(self) -> bool:
        return bool(self.objects) or self.clear


def _clip_box(b: Box) -> Box:
    x, y, w, h = b
    x0, y0 = min(1.0, max(0.0, x)), min(1.0, max(0.0, y))
    x1, y1 = min(1.0, max(0.0, x + w)), min(1.0, max(0.0, y + h))
    return (x0, y0, x1 - x0, y1 - y0)


def filter_objects(raw: Iterable[tuple[int, Box, float]]) -> tuple[ObjectBox, ...]:
    """The objects worth keeping: known kind, confident enough, wide enough; at most
    ``MAX_OBJECTS`` by confidence."""
    kept: list[ObjectBox] = []
    for kind, box, conf in raw:
        if not 0 <= kind < len(OBJECT_NAMES) or not conf >= SHOW_CONFIDENCE:
            continue
        b = _clip_box(box)
        if b[2] < MIN_OBJECT_WIDTH or b[3] <= 0:
            continue
        kept.append(ObjectBox(int(kind), b, float(conf)))
    kept.sort(key=lambda o: -o.confidence)
    return tuple(kept[:MAX_OBJECTS])


def _grid(sal: Saliency) -> NDArray[np.float64]:
    """Block means of the saliency map on a MASK_N × MASK_N grid."""
    a = np.asarray(sal, dtype=np.float64)
    h, w = a.shape
    ys = np.linspace(0, h, MASK_N + 1).astype(int)
    xs = np.linspace(0, w, MASK_N + 1).astype(int)
    rows = np.add.reduceat(a, ys[:-1], axis=0) / np.diff(ys)[:, None]
    return np.add.reduceat(rows, xs[:-1], axis=1) / np.diff(xs)[None, :]


def _components(m: NDArray[np.bool_]) -> list[NDArray[np.bool_]]:
    """4-connected regions of a small boolean grid, largest first."""
    seen = np.zeros_like(m)
    out: list[NDArray[np.bool_]] = []
    n_rows, n_cols = m.shape
    for r0, c0 in zip(*np.nonzero(m), strict=True):
        if seen[r0, c0]:
            continue
        region = np.zeros_like(m)
        stack = [(int(r0), int(c0))]
        seen[r0, c0] = True
        while stack:
            r, c = stack.pop()
            region[r, c] = True
            for rr, cc in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)):
                if 0 <= rr < n_rows and 0 <= cc < n_cols and m[rr, cc] and not seen[rr, cc]:
                    seen[rr, cc] = True
                    stack.append((rr, cc))
        out.append(region)
    out.sort(key=lambda g: -int(g.sum()))
    return out


def _cells_box(cells: NDArray[np.bool_]) -> Box:
    rows, cols = np.nonzero(cells)
    n = MASK_N
    return (cols.min() / n, rows.min() / n, (cols.max() + 1 - cols.min()) / n, (rows.max() + 1 - rows.min()) / n)


def _box_cells(b: Box) -> NDArray[np.bool_]:
    x, y, w, h = b
    n = MASK_N
    cells = np.zeros((n, n), dtype=bool)
    c0, r0 = int(math.floor(x * n)), int(math.floor(y * n))
    c1, r1 = max(c0 + 1, int(math.ceil((x + w) * n))), max(r0 + 1, int(math.ceil((y + h) * n)))
    cells[max(0, r0):min(n, r1), max(0, c0):min(n, c1)] = True
    return cells


def _inter(a: Box, b: Box) -> float:
    w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    return max(0.0, w) * max(0.0, h)


def _name_for(box: Box, objects: Sequence[ObjectBox]) -> int | None:
    best: tuple[float, int] | None = None
    for o in objects:
        inter = _inter(box, o.box)
        if inter <= 0:
            continue
        union = box[2] * box[3] + o.area - inter
        if inter / max(o.area, 1e-9) >= NAME_INSIDE or inter / max(union, 1e-9) >= NAME_IOU:
            score = inter * o.confidence
            if best is None or score > best[0]:
                best = (score, o.kind)
    return best[1] if best is not None else None


def _pack_mask(cells: NDArray[np.bool_]) -> bytes:
    return np.packbits(cells.astype(np.uint8).ravel()).tobytes()


def mask_grid(info: SubjectInfo) -> NDArray[np.bool_] | None:
    """The subject's mask as a MASK_N × MASK_N boolean grid over the photo (None: no subject)."""
    if info.mask is None:
        return None
    bits = np.unpackbits(np.frombuffer(info.mask, dtype=np.uint8))[: MASK_N * MASK_N]
    return bits.reshape(MASK_N, MASK_N).astype(bool)


def mask_array(info: SubjectInfo, shape: tuple[int, int]) -> NDArray[np.bool_] | None:
    """The mask upscaled to ``shape`` (height, width) by nearest cell."""
    g = mask_grid(info)
    if g is None:
        return None
    h, w = shape
    rows = np.minimum((np.arange(h) * MASK_N) // max(h, 1), MASK_N - 1)
    cols = np.minimum((np.arange(w) * MASK_N) // max(w, 1), MASK_N - 1)
    out: NDArray[np.bool_] = g[rows[:, None], cols[None, :]]
    return out


def _from_largest_object(objects: Sequence[ObjectBox]) -> SubjectInfo | None:
    by_area = sorted(objects, key=lambda o: -o.area)
    if not by_area or by_area[0].area < OBJECT_SUBJECT_MIN:
        return None
    if len(by_area) > 1 and by_area[0].area < 2 * by_area[1].area:
        return None
    top = by_area[0]
    return SubjectInfo(tuple(objects), True, top.box, _pack_mask(_box_cells(top.box)), top.area, 0.0,
                       top.kind, True)


def choose_subject(saliency: Saliency | None, objects: Sequence[ObjectBox]) -> SubjectInfo:
    """The main subject from a saliency map (any size, values 0–1 or raw) and the shown objects
    (contracts/subject-rules.md §2)."""
    objs = tuple(objects)
    if saliency is None or np.asarray(saliency).size == 0:
        return _from_largest_object(objs) or SubjectInfo(objs)
    s = np.asarray(saliency, dtype=np.float64)
    lo, hi = float(np.nanmin(s)), float(np.nanmax(s))
    if not hi - lo > 1e-6:
        return _from_largest_object(objs) or SubjectInfo(objs)
    s = (s - lo) / (hi - lo)
    grid = _grid(s)
    regions = _components(grid >= SALIENT)
    if not regions:
        return _from_largest_object(objs) or SubjectInfo(objs)
    biggest = int(regions[0].sum())
    cells = np.zeros_like(regions[0])
    for r in regions:
        if int(r.sum()) * 2 >= biggest:
            cells |= r
    area = float(cells.mean())
    inside, outside = grid[cells], grid[~cells]
    contrast = float(inside.mean() - (outside.mean() if outside.size else 0.0))
    border = np.concatenate([cells[0], cells[-1], cells[1:-1, 0], cells[1:-1, -1]])
    if (area < AREA_MIN or area > AREA_MAX or contrast < CONTRAST_MIN
            or float(border.mean()) > BORDER_MAX):
        return _from_largest_object(objs) or SubjectInfo(objs, area=area, contrast=max(0.0, contrast))
    box = _cells_box(cells)
    return SubjectInfo(objs, True, box, _pack_mask(cells), area, contrast, _name_for(box, objs))


# --- catalog blob (research R7) ----------------------------------------------------------------


def pack(info: SubjectInfo) -> bytes:
    flags = (_CLEAR if info.clear else 0) | (_NAMED if info.name is not None else 0) | (
        _FROM_OBJECT if info.from_object else 0)
    box = info.box or (0.0, 0.0, 0.0, 0.0)
    out = [_HEAD.pack(SUBJECTS_VERSION, flags, info.area, info.contrast, *box,
                      info.name if info.name is not None else 255)]
    if info.clear:
        out.append(info.mask if info.mask is not None and len(info.mask) == _MASK_BYTES else bytes(_MASK_BYTES))
    out.append(bytes([len(info.objects)]))
    out.extend(_OBJ.pack(o.kind, o.confidence, *o.box) for o in info.objects)
    return b"".join(out)


def unpack(data: bytes) -> SubjectInfo:
    version, flags, area, contrast, x, y, w, h, name = _HEAD.unpack_from(data, 0)
    pos = _HEAD.size
    clear = bool(flags & _CLEAR)
    mask = None
    if clear:
        mask = bytes(data[pos:pos + _MASK_BYTES])
        pos += _MASK_BYTES
    n = data[pos]
    pos += 1
    objects = []
    for _ in range(n):
        kind, conf, ox, oy, ow, oh = _OBJ.unpack_from(data, pos)
        pos += _OBJ.size
        objects.append(ObjectBox(kind, (float(ox), float(oy), float(ow), float(oh)), float(conf)))
    return SubjectInfo(tuple(objects), clear, (float(x), float(y), float(w), float(h)) if clear else None, mask,
                       float(area), float(contrast), name if flags & _NAMED else None,
                       bool(flags & _FROM_OBJECT), version)


def is_current(data: bytes | None) -> bool:
    return bool(data) and data is not None and data[0] == SUBJECTS_VERSION


# --- grouping signal (contracts/subject-rules.md §4) -------------------------------------------

UNNAMED = "subject"
SUBJECT_WEIGHT = 1.0


@dataclass(frozen=True)
class SubjectSign:
    """Weights per kind name; ``mask`` for an unnamed clear subject (mask IoU fallback)."""

    weights: Mapping[str, float]
    mask: NDArray[np.bool_] | None = None

    @property
    def empty(self) -> bool:
        return not self.weights and self.mask is None


def subject_sign(info: SubjectInfo | None, persons: Sequence[Box] | None = None) -> SubjectSign | None:
    """The grouping sign of one photo. ``persons``: face boxes from face recognition (when on);
    they replace the "person" objects. None: nothing analysed."""
    if info is None:
        return None
    weights: dict[str, float] = {}
    for o in info.objects:
        if persons is not None and o.kind == PERSON:
            continue
        weights[o.name] = weights.get(o.name, 0.0) + math.sqrt(max(o.area, 0.0))
    for b in persons or ():
        weights[OBJECT_NAMES[PERSON]] = weights.get(OBJECT_NAMES[PERSON], 0.0) + math.sqrt(max(b[2] * b[3], 0.0))
    if info.clear and info.subject_name is not None:
        weights[info.subject_name] = weights.get(info.subject_name, 0.0) + SUBJECT_WEIGHT
    mask = mask_grid(info) if info.clear and info.name is None else None
    return SubjectSign(weights, mask)


def subject_similarity(a: SubjectSign | None, b: SubjectSign | None) -> float | None:
    """Weighted Jaccard of two signs (0 different … 1 same); mask IoU when neither has a kind but
    both have an unnamed subject; None when either knows nothing."""
    if a is None or b is None or a.empty or b.empty:
        return None
    if a.weights or b.weights:
        if not a.weights or not b.weights:
            return 0.0
        keys = set(a.weights) | set(b.weights)
        lo = sum(min(a.weights.get(k, 0.0), b.weights.get(k, 0.0)) for k in keys)
        hi = sum(max(a.weights.get(k, 0.0), b.weights.get(k, 0.0)) for k in keys)
        return lo / hi if hi > 0 else None
    if a.mask is None or b.mask is None:
        return None
    union = int((a.mask | b.mask).sum())
    return int((a.mask & b.mask).sum()) / union if union else None
