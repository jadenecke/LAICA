"""The bundled subject / object models load and give well-formed output (feature 007, T007)."""

from __future__ import annotations

import time

import numpy as np
import pytest

from laica.imaging import subject_models as M
from tests.helpers.subject_infos import as_image, disc_photo

pytestmark = pytest.mark.skipif(
    not all(M.model_path(f).exists() for f in M.MODEL_SHA256), reason="model files missing")


def test_model_files_intact() -> None:
    for name in M.MODEL_SHA256:
        assert M.model_ok(name), name


def test_detect_boxes_are_fractions() -> None:
    rgb = np.asarray(as_image(disc_photo(True)[0]))
    assert rgb.shape[:2] == (1067, 1600)
    out = M.detect(rgb)
    assert isinstance(out, list)
    for kind, (x, y, w, h), conf in out:
        assert 0 <= kind < 80 and 0 < conf <= 1
        assert -0.1 <= x <= 1.1 and -0.1 <= y <= 1.1 and w > 0 and h > 0


def test_saliency_map() -> None:
    rgb = np.asarray(as_image(disc_photo(True)[0]))
    sal = M.saliency(rgb)
    assert sal.shape == (M.SALIENCY_SIZE, M.SALIENCY_SIZE)
    assert sal.dtype == np.float32 and float(sal.min()) >= 0 and float(sal.max()) <= 1


def test_letterbox_maps_back(monkeypatch: pytest.MonkeyPatch) -> None:
    """A raw detection at the letterboxed centre of a wide photo maps to the photo's centre."""
    m = M._get()  # noqa: SLF001
    n = len(m.grid)

    class Fake:
        def setInput(self, _blob: object) -> None:  # noqa: N802
            pass

        def forward(self) -> np.ndarray:
            out = np.zeros((1, n, 85), dtype=np.float32)
            # Cell at stride 32 whose centre is the middle of the photo (top part of the square).
            r = 416 / 1600
            cx, cy = 800 * r, 533.5 * r
            i = int(np.argmin(np.abs(m.grid[:, 0] * m.strides[:, 0] - cx) + np.abs(m.grid[:, 1] * m.strides[:, 0] - cy)
                              + (m.strides[:, 0] != 32) * 1e6))
            out[0, i, 0] = (cx - m.grid[i, 0] * 32) / 32
            out[0, i, 1] = (cy - m.grid[i, 1] * 32) / 32
            out[0, i, 2:4] = np.log(100 / 32)
            out[0, i, 4] = 1.0
            out[0, i, 5 + 16] = 0.9  # dog
            return out

    monkeypatch.setattr(m, "detector", Fake())
    [(kind, (x, y, w, h), conf)] = M.detect(np.zeros((1067, 1600, 3), dtype=np.uint8))
    assert kind == 16 and conf == pytest.approx(0.9)
    assert x + w / 2 == pytest.approx(0.5, abs=0.01) and y + h / 2 == pytest.approx(0.5, abs=0.01)
    assert w == pytest.approx(100 / 416, abs=0.01)


def test_analyse_and_speed() -> None:
    img = as_image(disc_photo(True)[0])
    M.analyse(img)  # warm up
    t = time.perf_counter()
    info = M.analyse(img)
    assert time.perf_counter() - t < 2.0
    assert info.version == 1
