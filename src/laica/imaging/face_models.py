"""Face finding and description with the bundled models (feature 005, research F1–F3).

YuNet (MIT) finds faces with five landmarks; SFace (Apache-2.0) describes each aligned face with
128 numbers. Both run through OpenCV (``FaceDetectorYN`` / ``FaceRecognizerSF``) on the CPU, one
instance per process (created lazily in the decode-pool workers). Nothing leaves the machine.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import threading
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

DETECTOR_FILE = "face_detection_yunet_2023mar.onnx"
RECOGNIZER_FILE = "face_recognition_sface_2021dec_int8.onnx"
MODEL_SHA256 = {
    DETECTOR_FILE: "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
    RECOGNIZER_FILE: "2b0e941e6f16cc048c20aee0c8e31f569118f65d702914540f7bfdc14048d78a",
}

# contracts/recognition-rules.md (version 1)
DETECT_EDGE = 1280
MIN_FACE_PX = 24
MIN_SCORE = 0.85
MAX_FACES = 40
CROP_PX = 96


@dataclass(frozen=True)
class FoundFace:
    box: tuple[float, float, float, float]  # x, y, w, h as fractions of the image
    landmarks: tuple[float, ...]  # 5 points, fractions
    score: float
    vector: bytes  # 128 float32, little-endian
    crop: bytes  # JPEG, CROP_PX square


def model_path(name: str) -> Path:
    return Path(str(resources.files("laica.models").joinpath(name)))


def model_ok(name: str) -> bool:
    """The bundled model file is intact (SHA-256 as recorded in contracts/licenses.md)."""
    return hashlib.sha256(model_path(name).read_bytes()).hexdigest() == MODEL_SHA256[name]


class _Models:
    def __init__(self) -> None:
        import cv2

        with contextlib.suppress(AttributeError):  # older OpenCV
            cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
        self.cv2 = cv2
        self.detector = cv2.FaceDetectorYN.create(str(model_path(DETECTOR_FILE)), "", (320, 320),
                                                  MIN_SCORE, 0.3, 5000)
        self.recognizer = cv2.FaceRecognizerSF.create(str(model_path(RECOGNIZER_FILE)), "")


_models: _Models | None = None
_lock = threading.Lock()


def _get() -> _Models:
    global _models
    with _lock:
        if _models is None:
            _models = _Models()
        return _models


def detection_image(img: Image.Image, edge: int = DETECT_EDGE) -> Image.Image:
    rgb = img.convert("RGB")
    if max(rgb.size) > edge:
        rgb = rgb.copy()
        rgb.thumbnail((edge, edge), Image.Resampling.BILINEAR)
    return rgb


def select_rows(rows: np.ndarray | None, width: int, height: int) -> list[np.ndarray]:
    """Detector rows (x, y, w, h, 5 × landmark, score) that pass the size and score limits,
    largest first, at most ``MAX_FACES``."""
    if rows is None or len(rows) == 0:
        return []
    kept = [r for r in rows if r[2] >= MIN_FACE_PX and r[3] >= MIN_FACE_PX and r[14] >= MIN_SCORE]
    kept.sort(key=lambda r: -(float(r[2]) * float(r[3])))
    return kept[:MAX_FACES]


def to_fractions(row: np.ndarray, width: int, height: int) -> tuple[tuple[float, float, float, float], tuple[float, ...]]:
    x, y, w, h = (float(v) for v in row[:4])
    box = (max(0.0, x / width), max(0.0, y / height), min(1.0, w / width), min(1.0, h / height))
    marks = tuple(float(row[4 + i]) / (width if i % 2 == 0 else height) for i in range(10))
    return box, marks


def _crop_jpeg(aligned_bgr: Any) -> bytes:
    rgb = Image.fromarray(np.ascontiguousarray(aligned_bgr[:, :, ::-1]))
    rgb = rgb.resize((CROP_PX, CROP_PX), Image.Resampling.BILINEAR)
    out = io.BytesIO()
    rgb.save(out, "JPEG", quality=80)
    return out.getvalue()


def analyse(img: Image.Image) -> list[FoundFace]:
    """All faces of an upright photo (any size; reduced to ``DETECT_EDGE``)."""
    m = _get()
    small = detection_image(img)
    bgr = np.ascontiguousarray(np.asarray(small)[:, :, ::-1])
    h, w = bgr.shape[:2]
    m.detector.setInputSize((w, h))
    _ok, rows = m.detector.detect(bgr)
    out: list[FoundFace] = []
    for row in select_rows(rows, w, h):
        aligned = m.recognizer.alignCrop(bgr, row)
        feature = np.asarray(m.recognizer.feature(aligned), dtype="<f4").reshape(-1)
        box, marks = to_fractions(row, w, h)
        out.append(FoundFace(box, marks, float(row[14]), feature.tobytes(), _crop_jpeg(aligned)))
    return out


def describe_aligned(aligned_bgr: Any) -> bytes:
    """The 128-number description of an already aligned 112×112 face (tests, calibration)."""
    feature = np.asarray(_get().recognizer.feature(aligned_bgr), dtype="<f4").reshape(-1)
    return feature.tobytes()
