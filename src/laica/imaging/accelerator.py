"""Graphics card for the AI models (constitution V: CPU-first, GPU-accelerated).

The subject and object models run through OpenCV DNN. When the user allows it (preference
``ai.accelerator`` = ``auto``, the default) and OpenCV finds a GPU through OpenCL, the networks
run there — on any platform whose graphics driver offers OpenCL (Apple silicon, most Windows and
Linux GPUs). Each process checks once that the GPU gives the same result as the CPU; on a
mismatch or any error the models fall back to the CPU for good, transparently. The face models
stay on the CPU: they are small and measured no faster on the GPU.

``LAICA_NO_GPU=1`` disables the GPU (tests, troubleshooting).
"""

from __future__ import annotations

import contextlib
import os
from typing import Any

AUTO = "auto"
CPU = "cpu"
CHOICES = (AUTO, CPU)


def _opencl_gpu(cv2: Any) -> Any | None:
    """The default OpenCL device if it is a GPU (None: none, or switched off)."""
    if os.environ.get("LAICA_NO_GPU"):
        return None
    try:
        if not cv2.ocl.haveOpenCL():
            return None
        cv2.ocl.setUseOpenCL(True)
        dev = cv2.ocl.Device.getDefault()
        return dev if dev.type() == cv2.ocl.Device_TYPE_GPU else None
    except Exception:  # noqa: BLE001 - a broken driver means: no GPU
        return None


def gpu_name() -> str | None:
    """The GPU LAICA can use for its models, e.g. "Apple M2 (OpenCL)"; None without one."""
    try:
        import cv2
    except ImportError:
        return None
    dev = _opencl_gpu(cv2)
    if dev is None:
        return None
    with contextlib.suppress(Exception):
        return f"{dev.name()} (OpenCL)"
    return "GPU (OpenCL)"


def wants_gpu(choice: str | None) -> bool:
    return (choice or AUTO) == AUTO


def use_gpu(net: Any, cv2: Any) -> None:
    net.setPreferableBackend(cv2.dnn.DNN_BACKEND_OPENCV)
    net.setPreferableTarget(cv2.dnn.DNN_TARGET_OPENCL)


def use_cpu(net: Any, cv2: Any) -> None:
    net.setPreferableBackend(cv2.dnn.DNN_BACKEND_OPENCV)
    net.setPreferableTarget(cv2.dnn.DNN_TARGET_CPU)


def available(cv2: Any) -> bool:
    return _opencl_gpu(cv2) is not None
