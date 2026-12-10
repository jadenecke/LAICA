"""The description models (feature 010, T017): shapes, the shared space and a caption. Marked
``models``; skipped when the model files are missing (they are not in git)."""

from __future__ import annotations

import numpy as np
import pytest
from PIL import Image, ImageDraw

from laica.imaging import description_models as dm

pytestmark = [pytest.mark.models,
              pytest.mark.skipif(not dm.available(), reason="description models not installed (not in git)")]


def _scene(colour: str, shape: str) -> Image.Image:
    img = Image.new("RGB", (640, 480), "white")
    d = ImageDraw.Draw(img)
    if shape == "circle":
        d.ellipse((170, 90, 470, 390), fill=colour)
    else:
        d.rectangle((170, 90, 470, 390), fill=colour)
    return img


def test_vectors_are_unit_length_and_share_one_space() -> None:
    red = dm.describe(_scene("red", "circle"))[0]
    blue = dm.describe(_scene("blue", "square"))[0]
    text = dm.text_vector("a red circle")
    assert red.shape == (512,) and abs(float(np.linalg.norm(red)) - 1) < 1e-3
    assert abs(float(np.linalg.norm(text)) - 1) < 1e-3
    assert float(text @ red) > float(text @ blue)


def test_a_caption_is_an_english_sentence() -> None:
    caption = dm.describe(_scene("red", "circle"))[1]
    assert caption and any(w in caption.lower() for w in ("red", "circle", "ball", "dot", "sphere"))
