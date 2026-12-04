"""Graphics card for the AI models (constitution V: CPU-first, GPU-accelerated).

The subject and object models run on the GPU through ONNX Runtime when the user allows it
(preference ``ai.accelerator`` = ``auto``, the default) and a GPU execution provider is
installed:

- macOS: Core ML (GPU and Neural Engine) — in the ``onnxruntime`` package LAICA depends on;
- Windows: DirectML — optional extra ``gpu-windows`` (``onnxruntime-directml``);
- Linux: CUDA — optional extra ``gpu-cuda`` (``onnxruntime-gpu``, needs CUDA).

Otherwise they run on the CPU through OpenCV, as before. Each process compares the GPU's result
with the CPU's once; on a mismatch or any error the models fall back to the CPU for good,
transparently. The face models stay on the CPU (small; no gain measured).

``LAICA_NO_GPU=1`` disables the GPU (tests, troubleshooting).
"""

from __future__ import annotations

import contextlib
import os
import sys
from pathlib import Path
from typing import Any

AUTO = "auto"
CPU = "cpu"
CHOICES = (AUTO, CPU)

# (ONNX Runtime provider, name shown to the user), in order of preference
PROVIDERS = (
    ("CoreMLExecutionProvider", "Apple GPU / Neural Engine (Core ML)"),
    ("DmlExecutionProvider", "GPU (DirectML)"),
    ("CUDAExecutionProvider", "NVIDIA GPU (CUDA)"),
)


def wants_gpu(choice: str | None) -> bool:
    return (choice or AUTO) == AUTO


def gpu_provider() -> str | None:
    """The best installed GPU provider of ONNX Runtime (None: none, or switched off)."""
    if os.environ.get("LAICA_NO_GPU"):
        return None
    try:
        import onnxruntime as ort
    except ImportError:
        return None
    try:
        available = set(ort.get_available_providers())
    except Exception:  # noqa: BLE001 - a broken runtime means: no GPU
        return None
    return next((p for p, _name in PROVIDERS if p in available), None)


def gpu_name() -> str | None:
    """What LAICA's models can run on besides the processor, for the settings; None: nothing."""
    provider = gpu_provider()
    return dict(PROVIDERS).get(provider) if provider else None


def _cache_dir() -> str | None:
    """Core ML compiles a model on first use; keep the result between sessions."""
    with contextlib.suppress(Exception):
        from laica.platform.paths import app_cache_dir

        path = Path(app_cache_dir()) / "coreml"
        path.mkdir(parents=True, exist_ok=True)
        return str(path)
    return None


def session(model: Path, provider: str) -> Any:
    """An ONNX Runtime session on ``provider`` (with the CPU for any unsupported layer)."""
    import onnxruntime as ort

    opts = ort.SessionOptions()
    opts.log_severity_level = 3
    opts.intra_op_num_threads = 1  # the GPU does the work; the CPU stays free for browsing
    tries: list[list[Any]] = []
    if provider == "CoreMLExecutionProvider":
        options: dict[str, str] = {"MLComputeUnits": "ALL"}
        cache = _cache_dir()
        if cache:
            options["ModelCacheDirectory"] = cache
        tries.append([(provider, options), "CPUExecutionProvider"])
    tries.append([provider, "CPUExecutionProvider"])
    error: Exception | None = None
    for providers in tries:
        try:
            return ort.InferenceSession(str(model), opts, providers=providers)
        except Exception as exc:  # noqa: BLE001 - try without provider options
            error = exc
    assert error is not None
    raise error


def lower_priority() -> None:
    """Run this process below normal priority (analysis processes): the window always wins."""
    if hasattr(os, "nice"):
        with contextlib.suppress(OSError):
            os.nice(15)
    elif sys.platform == "win32":
        with contextlib.suppress(Exception):
            import ctypes

            below_normal = 0x4000
            kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
            kernel32.SetPriorityClass(kernel32.GetCurrentProcess(), below_normal)
