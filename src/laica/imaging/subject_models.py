"""Named objects and the main subject with the bundled models (feature 007, research R1–R3).

YOLOX-tiny (Apache-2.0, Megvii) names everyday objects (80 kinds) with boxes; U²-Net-p
(Apache-2.0, Qin et al.; ONNX export by rembg, MIT) gives a saliency map — what stands out,
whatever it is. Both run through OpenCV DNN on the CPU, one instance per process (created lazily
in the decode-pool workers). Everything decided from their output lives in
``laica.core.subjects``. Nothing leaves the machine.
"""

from __future__ import annotations

import contextlib
import hashlib
import threading
from collections.abc import Iterator
from importlib import resources
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray
from PIL import Image

from laica.core import subjects as S

DETECTOR_FILE = "object_detection_yolox_tiny.onnx"
SALIENCY_FILE = "salient_u2netp.onnx"
MODEL_SHA256 = {
    DETECTOR_FILE: "427cc366d34e27ff7a03e2899b5e3671425c262ea2291f88bb942bc1cc70b0f7",
    SALIENCY_FILE: "309c8469258dda742793dce0ebea8e6dd393174f89934733ecc8b14c76f4ddd8",
}

# contracts/subject-rules.md §1
DETECT_SIZE = 416
DETECT_MIN_SCORE = 0.25  # raw candidates before NMS; core.subjects applies SHOW_CONFIDENCE
NMS_IOU = 0.45
SALIENCY_SIZE = 256
DNN_THREADS = 2
_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)


def model_path(name: str) -> Path:
    return Path(str(resources.files("laica.models").joinpath(name)))


def model_ok(name: str) -> bool:
    """The bundled model file is intact (SHA-256 as in contracts/licenses.md)."""
    return hashlib.sha256(model_path(name).read_bytes()).hexdigest() == MODEL_SHA256[name]


def _grid(size: int) -> tuple[NDArray[np.float32], NDArray[np.float32]]:
    grids, strides = [], []
    for stride in (8, 16, 32):
        n = size // stride
        yv, xv = np.meshgrid(np.arange(n), np.arange(n), indexing="ij")
        grids.append(np.stack([xv, yv], -1).reshape(-1, 2))
        strides.append(np.full((n * n, 1), stride))
    return np.concatenate(grids).astype(np.float32), np.concatenate(strides).astype(np.float32)


class _Models:
    def __init__(self) -> None:
        import cv2

        with contextlib.suppress(AttributeError):  # older OpenCV
            cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
        self.cv2 = cv2
        self.detector = cv2.dnn.readNet(str(model_path(DETECTOR_FILE)))
        self.saliency = cv2.dnn.readNet(str(model_path(SALIENCY_FILE)))
        self.grid, self.strides = _grid(DETECT_SIZE)
        self.lock = threading.Lock()  # one net call at a time per process (threads share the nets)


_models: _Models | None = None
_lock = threading.Lock()


def _get() -> _Models:
    global _models
    with _lock:
        if _models is None:
            _models = _Models()
        return _models


@contextlib.contextmanager
def _threads(cv2: Any) -> Iterator[None]:
    before = cv2.getNumThreads()
    cv2.setNumThreads(DNN_THREADS)
    try:
        yield
    finally:
        cv2.setNumThreads(before)


def detect(rgb: NDArray[np.uint8]) -> list[tuple[int, S.Box, float]]:
    """Raw object boxes (kind, box as fractions, confidence) of an RGB array, after per-kind NMS."""
    m = _get()
    cv2 = m.cv2
    h, w = rgb.shape[:2]
    r = min(DETECT_SIZE / h, DETECT_SIZE / w)
    nw, nh = max(1, int(round(w * r))), max(1, int(round(h * r)))
    pad = np.full((DETECT_SIZE, DETECT_SIZE, 3), 114, dtype=np.uint8)
    pad[:nh, :nw] = cv2.resize(np.ascontiguousarray(rgb[:, :, ::-1]), (nw, nh), interpolation=cv2.INTER_LINEAR)
    blob = cv2.dnn.blobFromImage(pad)  # BGR, 0–255, NCHW
    with m.lock, _threads(cv2):
        m.detector.setInput(blob)
        out = np.asarray(m.detector.forward())[0]
    xy = (out[:, :2] + m.grid) * m.strides
    wh = np.exp(np.clip(out[:, 2:4], -10, 10)) * m.strides
    scores = out[:, 4:5] * out[:, 5:]
    kinds = scores.argmax(1)
    conf = scores.max(1)
    keep = conf >= DETECT_MIN_SCORE
    if not keep.any():
        return []
    boxes = np.concatenate([xy - wh / 2, wh], 1)[keep] / r
    kinds, conf = kinds[keep], conf[keep]
    idx = np.asarray(cv2.dnn.NMSBoxesBatched(boxes.tolist(), conf.tolist(), kinds.tolist(),
                                             DETECT_MIN_SCORE, NMS_IOU)).reshape(-1)
    return [(int(kinds[i]), (float(boxes[i, 0] / w), float(boxes[i, 1] / h), float(boxes[i, 2] / w),
                             float(boxes[i, 3] / h)), float(conf[i])) for i in idx]


def saliency(rgb: NDArray[np.uint8]) -> NDArray[np.float32]:
    """The saliency map (``SALIENCY_SIZE``², 0–1) of an RGB array: what stands out."""
    m = _get()
    cv2 = m.cv2
    x = cv2.resize(rgb, (SALIENCY_SIZE, SALIENCY_SIZE), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
    x = (x - _MEAN) / _STD
    blob = np.ascontiguousarray(x.transpose(2, 0, 1)[None])
    with m.lock, _threads(cv2):
        m.saliency.setInput(blob)
        out = np.asarray(m.saliency.forward())
    sal = out.reshape(out.shape[-2], out.shape[-1]).astype(np.float32)
    lo, hi = float(sal.min()), float(sal.max())
    return (sal - lo) / (hi - lo) if hi - lo > 1e-6 else np.zeros_like(sal)


def analyse(img: Image.Image) -> S.SubjectInfo:
    """Objects and main subject of an upright photo (any size; the models reduce it)."""
    rgb = np.asarray(img.convert("RGB"))
    objects = S.filter_objects(detect(rgb))
    return S.choose_subject(saliency(rgb), objects)
