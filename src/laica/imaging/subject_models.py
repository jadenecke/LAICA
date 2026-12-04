"""Named objects and the main subject with the bundled models (feature 007, research R1–R3).

YOLOX-tiny (Apache-2.0, Megvii) names everyday objects (80 kinds) with boxes; U²-Net-p
(Apache-2.0, Qin et al.; ONNX export by rembg, MIT) gives a saliency map — what stands out,
whatever it is. Both run through OpenCV DNN, on the GPU when allowed and available (OpenCL,
``imaging.accelerator``; checked against the CPU once per process, CPU fallback on any error),
otherwise on the CPU; one instance per process (created lazily in the decode-pool workers). Everything decided from their output lives in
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
from laica.imaging import accelerator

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
        self.on_gpu = False
        self.gpu_checked = False  # the GPU was compared with the CPU once (or found unusable)

    def set_device(self, want_gpu: bool) -> None:
        """Use the GPU if wanted, available and giving the CPU's results; else the CPU."""
        cv2 = self.cv2
        if want_gpu and not self.gpu_checked:
            self.gpu_checked = True
            self.on_gpu = accelerator.available(cv2) and self._gpu_matches()
        elif not want_gpu:
            self.on_gpu = False
        for net in (self.detector, self.saliency):
            (accelerator.use_gpu if self.on_gpu else accelerator.use_cpu)(net, cv2)

    def _gpu_matches(self) -> bool:
        cv2 = self.cv2
        x = np.random.default_rng(7).random((1, 3, DETECT_SIZE, DETECT_SIZE), dtype=np.float32) * 255
        try:
            outs = []
            for use in (accelerator.use_cpu, accelerator.use_gpu):
                use(self.detector, cv2)
                self.detector.setInput(x)
                outs.append(np.asarray(self.detector.forward()).copy())
        except Exception:  # noqa: BLE001 - no usable GPU
            return False
        scale = float(np.abs(outs[0]).max()) or 1.0
        return bool(np.isfinite(outs[1]).all()) and float(np.abs(outs[0] - outs[1]).max()) <= 1e-3 * scale

    def forward(self, net: Any, blob: Any) -> Any:
        """Run ``net``; a failure on the GPU switches this process to the CPU and retries."""
        try:
            net.setInput(blob)
            return net.forward()
        except Exception:
            if not self.on_gpu:
                raise
            self.on_gpu = False
            for n in (self.detector, self.saliency):
                accelerator.use_cpu(n, self.cv2)
            net.setInput(blob)
            return net.forward()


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


def device(gpu: bool = True) -> str:
    """Prepare the models for this process and say where they run ("gpu" / "cpu")."""
    m = _get()
    with m.lock:
        m.set_device(gpu)
        return "gpu" if m.on_gpu else "cpu"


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
        out = np.asarray(m.forward(m.detector, blob))[0]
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
        out = np.asarray(m.forward(m.saliency, blob))
    sal = out.reshape(out.shape[-2], out.shape[-1]).astype(np.float32)
    lo, hi = float(sal.min()), float(sal.max())
    return (sal - lo) / (hi - lo) if hi - lo > 1e-6 else np.zeros_like(sal)


def analyse(img: Image.Image, gpu: bool = True) -> S.SubjectInfo:
    """Objects and main subject of an upright photo (any size; the models reduce it); on the GPU
    when ``gpu`` and one is usable."""
    device(gpu)
    rgb = np.asarray(img.convert("RGB"))
    objects = S.filter_objects(detect(rgb))
    return S.choose_subject(saliency(rgb), objects)
