"""Synthetic scenes for grouping tests (feature 003, contracts/grouping-rules.md test obligations).

Everything is generated from a seed, so tests need no binary fixtures:

* ``scene(kind, seed)``: one photo of a "subject" (shapes on a coloured background); different
  kinds or seeds give clearly different photos.
* ``burst(n, seed, shift_px, noise)``: ``n`` frames of the same scene, each moved a little and
  with sensor-like noise, as a burst of a still subject.
* ``pan(n, step)``: ``n`` frames of a slow pan over a long, varied panorama: neighbours look
  alike, the first and the last frame do not.
* ``write_series(folder, specs)``: writes JPGs (and optionally DNGs) with capture times.
"""

from __future__ import annotations

import colorsys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from tests.helpers.raw_fixtures import ExifInfo, make_dng, write_jpeg

SIZE = (240, 160)  # frame size; descriptors work on downscaled copies anyway
KINDS = ("bird", "person", "sunset", "forest", "city", "water")


def _rgb(h: float, s: float, v: float) -> tuple[int, int, int]:
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, s, v)
    return int(r * 255), int(g * 255), int(b * 255)


def _canvas(kind: str, seed: int, width: int, height: int) -> Image.Image:
    """A scene: a two-tone background gradient plus a few large shapes, all from the seed."""
    rng = np.random.default_rng((KINDS.index(kind) if kind in KINDS else 99) * 7919 + seed)
    hue = rng.random()
    top = np.array(_rgb(hue, 0.3 + 0.5 * rng.random(), 0.4 + 0.6 * rng.random()), float)
    bottom = np.array(_rgb(hue + 0.15 + 0.5 * rng.random(), 0.2 + 0.7 * rng.random(),
                           0.2 + 0.7 * rng.random()), float)
    t = np.linspace(0, 1, height)[:, None, None]
    bg = (top * (1 - t) + bottom * t).repeat(width, axis=1).astype(np.uint8)
    img = Image.fromarray(bg, "RGB")
    draw = ImageDraw.Draw(img)
    n = int(rng.integers(3, 7)) * max(1, width // SIZE[0])
    for _ in range(n):
        w = int(rng.integers(height // 5, height // 2))
        h = int(rng.integers(height // 5, height // 2))
        x = int(rng.integers(-w // 2, width - w // 2))
        y = int(rng.integers(-h // 2, height - h // 2))
        color = _rgb(rng.random(), 0.4 + 0.6 * rng.random(), 0.3 + 0.7 * rng.random())
        if rng.random() < 0.5:
            draw.ellipse((x, y, x + w, y + h), fill=color)
        else:
            draw.rectangle((x, y, x + w, y + h), fill=color)
    return img


def _noisy(img: Image.Image, noise: float, rng: np.random.Generator) -> Image.Image:
    if noise <= 0:
        return img
    a = np.asarray(img, dtype=np.float32)
    a = a + rng.normal(0.0, noise, a.shape)
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), "RGB")


def scene(kind: str, seed: int = 0, size: tuple[int, int] = SIZE) -> Image.Image:
    """One photo of ``kind`` (see ``KINDS``); other kinds and seeds look clearly different."""
    return _canvas(kind, seed, *size)


def burst(n: int, seed: int = 0, shift_px: int = 1, noise: float = 4.0, kind: str = "bird",
          size: tuple[int, int] = SIZE) -> list[Image.Image]:
    """``n`` frames of one scene, each shifted by ``shift_px`` more and with fresh noise."""
    margin = shift_px * n + 1
    base = _canvas(kind, seed, size[0] + margin, size[1] + margin)
    rng = np.random.default_rng(seed + 1_000_003)
    frames = []
    for i in range(n):
        dx = shift_px * i
        dy = (shift_px * i) // 2
        crop = base.crop((dx, dy, dx + size[0], dy + size[1]))
        frames.append(_noisy(crop, noise, rng))
    return frames


def pan(n: int, step: int = 6, seed: int = 0, noise: float = 3.0,
        size: tuple[int, int] = SIZE) -> list[Image.Image]:
    """``n`` frames of a pan over a long scene whose colours change along the way.

    With the default step, neighbouring frames score ≥ ``S_NEAR`` while the similarity to the
    first frame drops below ``S_ANCHOR`` after about five frames (the anchor rule).
    """
    width = size[0] + step * n
    rng = np.random.default_rng(seed + 77)
    # A panorama whose hue drifts from one end to the other, with shapes along the way.
    a = np.zeros((size[1], width, 3), np.uint8)
    for x in range(width):
        f = x / max(1, width - 1)
        top = _rgb(0.05 + 0.6 * f, 0.6, 0.9)
        bottom = _rgb(0.35 + 0.6 * f, 0.7, 0.35 + 0.4 * f)
        t = np.linspace(0, 1, size[1])[:, None]
        a[:, x, :] = (np.array(top) * (1 - t) + np.array(bottom) * t).astype(np.uint8)
    canvas = Image.fromarray(a, "RGB")
    draw = ImageDraw.Draw(canvas)
    for _ in range(max(3, width // 60)):
        w = int(rng.integers(20, 60))
        x = int(rng.integers(0, width - w))
        y = int(rng.integers(0, size[1] - w))
        draw.ellipse((x, y, x + w, y + w), fill=_rgb(rng.random(), 0.8, 0.8))
    frames = []
    for i in range(n):
        crop = canvas.crop((i * step, 0, i * step + size[0], size[1]))
        frames.append(_noisy(crop, noise, rng))
    return frames


@dataclass(frozen=True)
class Shot:
    """One photo to write: base name, pixels, capture time, and whether a RAW is added."""

    name: str
    image: Image.Image
    time: datetime | None
    raw: bool = False


def shots(prefix: str, images: Sequence[Image.Image], start: datetime, gap_s: float,
          first: int = 0, raw: bool = False) -> list[Shot]:
    """Name images ``<prefix>_<n>`` with capture times ``gap_s`` apart from ``start``."""
    from datetime import timedelta

    return [
        Shot(f"{prefix}_{first + i:04d}", img, start + timedelta(seconds=gap_s * i), raw)
        for i, img in enumerate(images)
    ]


def write_series(folder: Path, specs: Iterable[Shot]) -> Path:
    """Write each shot as ``<name>.JPG`` (plus ``<name>.DNG`` if ``raw``) with EXIF times."""
    folder.mkdir(parents=True, exist_ok=True)
    for shot in specs:
        sub = None
        if shot.time is not None:
            sub = f"{shot.time.microsecond // 10000:02d}"
        exif = ExifInfo(capture_time=shot.time.replace(microsecond=0) if shot.time else None,
                        subsec=sub, orientation=1)
        write_jpeg(folder / f"{shot.name}.JPG", *shot.image.size, exif=exif, image=shot.image)
        if shot.raw:
            make_dng(folder / f"{shot.name}.DNG", width=120, height=80, exif=exif)
    return folder
