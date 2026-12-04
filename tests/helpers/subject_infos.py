"""Synthetic subjects, objects, saliency maps and photos for feature 007 tests (T004)."""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray
from PIL import Image

from laica.core import subjects as S
from laica.core.subjects import Box, ObjectBox, SubjectInfo


def kind(name: str) -> int:
    return S.OBJECT_NAMES.index(name)


def obj(name: str, box: Box, confidence: float = 0.8) -> ObjectBox:
    return ObjectBox(kind(name), box, confidence)


def disc_map(size: int = 256, centre: tuple[float, float] = (0.5, 0.5), radius: float = 0.2,
             level: float = 1.0, background: float = 0.0) -> NDArray[np.float32]:
    yy, xx = np.mgrid[0:size, 0:size] / size
    m = np.full((size, size), background, dtype=np.float32)
    m[(xx - centre[0]) ** 2 + (yy - centre[1]) ** 2 <= radius ** 2] = level
    return m


def two_blobs(size: int = 256) -> NDArray[np.float32]:
    return np.maximum(disc_map(size, (0.3, 0.5), 0.12), disc_map(size, (0.7, 0.5), 0.11))


def border_filling(size: int = 256) -> NDArray[np.float32]:
    m = np.ones((size, size), dtype=np.float32)
    m[size // 3: 2 * size // 3, size // 3: 2 * size // 3] = 0.0
    return m


def flat_noise(size: int = 256, seed: int = 1) -> NDArray[np.float32]:
    return np.random.default_rng(seed).uniform(0.4, 0.6, (size, size)).astype(np.float32)


def named_subject(name: str = "dog", box: Box = (0.3, 0.3, 0.4, 0.4)) -> SubjectInfo:
    return S.choose_subject(disc_map(centre=(box[0] + box[2] / 2, box[1] + box[3] / 2), radius=box[2] / 2),
                            [obj(name, box)])


def unnamed_subject(centre: tuple[float, float] = (0.5, 0.5), radius: float = 0.2) -> SubjectInfo:
    return S.choose_subject(disc_map(centre=centre, radius=radius), [])


def no_subject() -> SubjectInfo:
    return SubjectInfo()


def busy_scene() -> SubjectInfo:
    objs = [obj("person", (0.05 + 0.15 * i, 0.4, 0.1, 0.4)) for i in range(6)]
    return S.choose_subject(flat_noise(), objs)


def _texture(h: int, w: int, seed: int = 3) -> NDArray[np.float32]:
    rng = np.random.default_rng(seed)
    t = rng.uniform(0.15, 0.85, (h // 8 + 1, w // 8 + 1)).astype(np.float32)
    return np.kron(t, np.ones((8, 8), dtype=np.float32))[:h, :w]


def _blur(a: NDArray[np.float32], r: int) -> NDArray[np.float32]:
    out = a.copy()
    for axis in (0, 1):
        acc = np.zeros_like(out)
        for d in range(-r, r + 1):
            acc += np.roll(out, d, axis=axis)
        out = acc / (2 * r + 1)
    return out


def disc_photo(sharp_subject: bool, size: tuple[int, int] = (1600, 1067),
               centre: tuple[float, float] = (0.5, 0.5), radius: float = 0.2,
               blur: int = 6) -> tuple[NDArray[np.float32], Box, NDArray[np.bool_]]:
    """A greyscale photo (0–1): a textured disc (the subject) on a textured background, one of
    them blurred. Returns (grey, subject box, full-size subject mask)."""
    w, h = size
    sharp = _texture(h, w)
    soft = _blur(_texture(h, w, seed=5), blur)
    yy, xx = np.mgrid[0:h, 0:w]
    r = radius * w
    inside = (xx - centre[0] * w) ** 2 + (yy - centre[1] * h) ** 2 <= r ** 2
    grey = np.where(inside, sharp if sharp_subject else soft, soft if sharp_subject else sharp).astype(np.float32)
    box = (centre[0] - radius, centre[1] - r / h, 2 * radius, 2 * r / h)
    return grey, box, inside


def as_image(grey: NDArray[np.float32]) -> Image.Image:
    return Image.fromarray((np.clip(grey, 0, 1) * 255).astype(np.uint8)).convert("RGB")
