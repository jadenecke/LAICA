"""The bundled face models and their wrapper (feature 005, T007; research F1–F3)."""

from __future__ import annotations

import numpy as np
from PIL import Image

from laica.imaging import face_models as fm
from tests.helpers import scenes


def test_models_are_bundled_and_intact() -> None:
    for name in (fm.DETECTOR_FILE, fm.RECOGNIZER_FILE):
        assert fm.model_path(name).is_file()
        assert fm.model_ok(name), name


def test_no_faces_in_scenes_without_people() -> None:
    for kind in ("forest", "water"):
        assert fm.analyse(scenes.scene(kind, 2, size=(640, 427))) == []


def test_large_images_are_reduced() -> None:
    img = Image.new("RGB", (6000, 4000), (90, 90, 90))
    assert max(fm.detection_image(img).size) == fm.DETECT_EDGE
    assert fm.analyse(img) == []


def _row(x: float, y: float, w: float, h: float, score: float) -> np.ndarray:
    marks = [x + w * 0.3, y + h * 0.4, x + w * 0.7, y + h * 0.4, x + w * 0.5, y + h * 0.6,
             x + w * 0.35, y + h * 0.8, x + w * 0.65, y + h * 0.8]
    return np.array([x, y, w, h, *marks, score], dtype=np.float32)


def test_rows_are_filtered_and_ordered() -> None:
    rows = np.stack([
        _row(10, 10, 30, 30, 0.95),    # kept
        _row(100, 10, 20, 40, 0.99),   # too narrow (< MIN_FACE_PX)
        _row(200, 10, 80, 90, 0.90),   # kept, largest
        _row(300, 10, 50, 50, 0.50),   # too uncertain
    ])
    kept = fm.select_rows(rows, 640, 480)
    assert [float(r[2]) for r in kept] == [80.0, 30.0]
    many = np.stack([_row(i, 0, 30, 30, 0.9) for i in range(fm.MAX_FACES + 5)])
    assert len(fm.select_rows(many, 640, 480)) == fm.MAX_FACES
    assert fm.select_rows(None, 640, 480) == []


def test_fractions() -> None:
    box, marks = fm.to_fractions(_row(64, 48, 128, 96, 0.9), 640, 480)
    assert box == (0.1, 0.1, 0.2, 0.2)
    assert len(marks) == 10 and all(0 <= v <= 1 for v in marks)


def test_description_has_128_float32_values() -> None:
    aligned = (np.random.default_rng(0).random((112, 112, 3)) * 255).astype(np.uint8)
    v = fm.describe_aligned(aligned)
    assert len(v) == 128 * 4
    assert np.isfinite(np.frombuffer(v, dtype="<f4")).all()
