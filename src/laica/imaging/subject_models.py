"""Named objects and the main subject with the bundled models (feature 007, research R1–R3).

YOLOX-tiny (Apache-2.0, Megvii) names everyday objects (80 kinds) with boxes; U²-Net-p
(Apache-2.0, Qin et al.; ONNX export by rembg, MIT) gives a saliency map — what stands out,
whatever it is. They run on the GPU through ONNX Runtime when allowed and available
(``imaging.accelerator``: Core ML, DirectML or CUDA; checked against the CPU once per process,
CPU fallback on any error), otherwise through OpenCV DNN on the CPU; one instance per process
(created lazily in the analysis worker). Everything decided from their output lives in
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
SALIENCY_SIZE = 256  # CPU (OpenCV accepts any size; 256 is faster than the trained 320)
GPU_SALIENCY_SIZE = 320  # GPU (ONNX Runtime needs the model's own input size)
DNN_THREADS = 1  # CPU threads per model call: the analysis must not compete with browsing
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
    """The two models of one process: OpenCV DNN on the CPU, and — when wanted and available —
    ONNX Runtime sessions on the GPU (``imaging.accelerator``)."""

    def __init__(self) -> None:
        import cv2

        with contextlib.suppress(AttributeError):  # older OpenCV
            cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
        self.cv2 = cv2
        self.detector = cv2.dnn.readNet(str(model_path(DETECTOR_FILE)))
        self.saliency = cv2.dnn.readNet(str(model_path(SALIENCY_FILE)))
        self.grid, self.strides = _grid(DETECT_SIZE)
        self.lock = threading.Lock()  # one model call at a time per process (threads share them)
        self.gpu: tuple[Any, Any] | None = None  # (detector, saliency) sessions on the GPU
        self.on_gpu = False
        self.gpu_checked = False  # the GPU was tried once (and compared with the CPU)

    # -- device --------------------------------------------------------------------------------

    def set_device(self, want_gpu: bool) -> None:
        """Use the GPU if wanted, available and giving the CPU's results; else the CPU."""
        if want_gpu and not self.gpu_checked:
            self.gpu_checked = True
            provider = accelerator.gpu_provider()
            if provider is not None:
                try:
                    self.gpu = (accelerator.session(model_path(DETECTOR_FILE), provider),
                                accelerator.session(model_path(SALIENCY_FILE), provider))
                except Exception:  # noqa: BLE001 - no usable GPU
                    self.gpu = None
            self.on_gpu = self.gpu is not None and self._gpu_matches()
            if not self.on_gpu:
                self.gpu = None
        elif not want_gpu:
            self.on_gpu = False
        elif self.gpu is not None:
            self.on_gpu = True

    def _gpu_matches(self) -> bool:
        """The GPU finds what the CPU finds on a fixed test image (half precision allowed)."""
        img = _check_image()
        try:
            self.on_gpu = False
            cpu = (self.run_detector(_detector_blob(img, self.cv2)[0]), self.run_saliency(img))
            self.on_gpu = True
            gpu = (self.run_detector(_detector_blob(img, self.cv2)[0]), self.run_saliency(img))
        except Exception:  # noqa: BLE001
            self.on_gpu = False
            return False
        det_scale = float(np.abs(cpu[0]).max()) or 1.0
        det_ok = bool(np.isfinite(gpu[0]).all()) and float(np.abs(cpu[0] - gpu[0]).max()) <= 0.1 * det_scale
        sal_cpu = self.cv2.resize(cpu[1], (64, 64), interpolation=self.cv2.INTER_AREA)
        sal_gpu = self.cv2.resize(gpu[1], (64, 64), interpolation=self.cv2.INTER_AREA)
        sal_ok = bool(np.isfinite(sal_gpu).all()) and float(np.abs(sal_cpu - sal_gpu).mean()) <= 0.08
        return det_ok and sal_ok

    def _to_cpu(self) -> None:
        self.on_gpu = False
        self.gpu = None

    # -- running -------------------------------------------------------------------------------

    def run_detector(self, blob: NDArray[np.float32]) -> NDArray[np.float32]:
        """Raw YOLOX output (3549 × 85) of a letterboxed 416² BGR blob."""
        if self.on_gpu and self.gpu is not None:
            try:
                sess = self.gpu[0]
                out: NDArray[np.float32] = np.asarray(sess.run(None, {sess.get_inputs()[0].name: blob})[0],
                                                      dtype=np.float32)[0]
                return out
            except Exception:  # noqa: BLE001 - a GPU failure: this process stays on the CPU
                self._to_cpu()
        with _threads(self.cv2):
            self.detector.setInput(blob)
            raw: NDArray[np.float32] = np.asarray(self.detector.forward(), dtype=np.float32)[0]
            return raw

    def run_saliency(self, rgb: NDArray[np.uint8]) -> NDArray[np.float32]:
        """The raw saliency map: on the GPU at the model's own 320², on the CPU at SALIENCY_SIZE."""
        if self.on_gpu and self.gpu is not None:
            try:
                sess = self.gpu[1]
                out = sess.run(None, {sess.get_inputs()[0].name: _saliency_blob(rgb, GPU_SALIENCY_SIZE, self.cv2)})[0]
                out = np.asarray(out)
                return out.reshape(out.shape[-2], out.shape[-1]).astype(np.float32)
            except Exception:  # noqa: BLE001
                self._to_cpu()
        with _threads(self.cv2):
            self.saliency.setInput(_saliency_blob(rgb, SALIENCY_SIZE, self.cv2))
            out = np.asarray(self.saliency.forward())
        return out.reshape(out.shape[-2], out.shape[-1]).astype(np.float32)


def _check_image() -> NDArray[np.uint8]:
    """A fixed test image: a textured disc on a smooth background."""
    yy, xx = np.mgrid[0:400, 0:600]
    rng = np.random.default_rng(3)
    base = np.dstack([90 + 0.1 * xx, 120 + 0.05 * yy, np.full_like(xx, 140, dtype=np.float64)])
    disc = (xx - 300) ** 2 + (yy - 200) ** 2 <= 110 ** 2
    base[disc] = rng.uniform(20, 235, (int(disc.sum()), 3))
    image: NDArray[np.uint8] = np.clip(base, 0, 255).astype(np.uint8)
    return image


def _detector_blob(rgb: NDArray[np.uint8], cv2: Any) -> tuple[NDArray[np.float32], float]:
    """Letterboxed BGR 0–255 NCHW blob at DETECT_SIZE and the scale used."""
    h, w = rgb.shape[:2]
    r = min(DETECT_SIZE / h, DETECT_SIZE / w)
    nw, nh = max(1, int(round(w * r))), max(1, int(round(h * r)))
    pad = np.full((DETECT_SIZE, DETECT_SIZE, 3), 114, dtype=np.uint8)
    pad[:nh, :nw] = cv2.resize(np.ascontiguousarray(rgb[:, :, ::-1]), (nw, nh), interpolation=cv2.INTER_LINEAR)
    return np.asarray(cv2.dnn.blobFromImage(pad), dtype=np.float32), r


def _saliency_blob(rgb: NDArray[np.uint8], size: int, cv2: Any) -> NDArray[np.float32]:
    x = cv2.resize(rgb, (size, size), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
    x = (x - _MEAN) / _STD
    return np.ascontiguousarray(x.transpose(2, 0, 1)[None]).astype(np.float32)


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
    blob, r = _detector_blob(rgb, cv2)
    with m.lock:
        out = m.run_detector(blob)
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
    """The saliency map (0–1; ``SALIENCY_SIZE``² on the CPU, 320² on the GPU): what stands out."""
    m = _get()
    with m.lock:
        sal = m.run_saliency(rgb)
    lo, hi = float(sal.min()), float(sal.max())
    return (sal - lo) / (hi - lo) if hi - lo > 1e-6 else np.zeros_like(sal)


def analyse(img: Image.Image, gpu: bool = True) -> S.SubjectInfo:
    """Objects and main subject of an upright photo (any size; the models reduce it); on the GPU
    when ``gpu`` and one is usable."""
    device(gpu)
    rgb = np.asarray(img.convert("RGB"))
    objects = S.filter_objects(detect(rgb))
    return S.choose_subject(saliency(rgb), objects)
