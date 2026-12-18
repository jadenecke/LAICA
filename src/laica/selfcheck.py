"""``laica --self-check`` (feature 014, contracts/build-and-selfcheck.md).

Loads what a built app must carry, through the app's own loaders, so a missing data file, native
library or hidden import fails here instead of in the user's hands: the bundled models (faces,
objects, main subject), the vocabularies, the licence texts, Qt's platform plugin, and a worker
process (the frozen app must start workers without starting another LAICA). No window, no network,
nothing written to LAICA's folders. The large description models are downloaded on first start
and only reported.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Callable
from importlib import resources

_PLATFORM_PLUGIN = {"darwin": "libqcocoa", "win32": "qwindows", "linux": "libqxcb"}


def _ping() -> int:
    """Runs in a worker process."""
    return os.getpid()


def _faces() -> str:
    from laica.imaging import face_models as fm

    for name in (fm.DETECTOR_FILE, fm.RECOGNIZER_FILE):
        if not fm.model_ok(name):
            raise RuntimeError(f"{name} is damaged or missing")
    fm._Models()  # noqa: SLF001 - the app's own loader
    return "YuNet + SFace (OpenCV)"


def _subjects() -> str:
    from laica.imaging import subject_models as sm

    for name in (sm.DETECTOR_FILE, sm.SALIENCY_FILE):
        if not sm.model_ok(name):
            raise RuntimeError(f"{name} is damaged or missing")
    sm._Models()  # noqa: SLF001
    import onnxruntime as ort

    ort.InferenceSession(str(sm.model_path(sm.DETECTOR_FILE)), providers=["CPUExecutionProvider"])
    return f"YOLOX-tiny + U²-Net-p (OpenCV, ONNX Runtime {ort.__version__})"


def _vocabularies() -> str:
    from laica.core.caption_tokens import CaptionTokens
    from laica.core.clip_tokens import ClipTokenizer
    from laica.imaging import caption_model, clip_model

    if not clip_model.file_ok(clip_model.VOCAB_FILE):
        raise RuntimeError("CLIP vocabulary damaged or missing")
    ClipTokenizer.from_file(clip_model.model_path(clip_model.VOCAB_FILE))
    CaptionTokens.from_file(clip_model.model_path(caption_model.VOCAB_FILE))
    return "CLIP and Florence-2 vocabularies"


def _licences() -> str:
    texts = [p for p in resources.files("laica.licenses").iterdir() if p.name.endswith(".txt")]
    if len(texts) < 10:
        raise RuntimeError(f"only {len(texts)} licence texts")
    return f"{len(texts)} licence texts"


def _qt_platform() -> str:
    from PySide6.QtCore import QLibraryInfo

    folder = os.path.join(QLibraryInfo.path(QLibraryInfo.LibraryPath.PluginsPath), "platforms")
    want = _PLATFORM_PLUGIN.get(sys.platform)
    found = sorted(os.listdir(folder)) if os.path.isdir(folder) else []
    if want is not None and not any(f.startswith(want) for f in found):
        raise RuntimeError(f"no {want} in {folder}")
    return f"Qt platform plugin ({want or 'any'})"


def _worker() -> str:
    from laica.imaging.decode_pool import DecodePool

    pool = DecodePool(processes=1)
    try:
        pid = pool.run(_ping)
    finally:
        pool.shutdown()
    if pid == os.getpid():
        raise RuntimeError("the task ran in this process, not in a worker")
    return "worker process"


def _large_models() -> str:
    from laica.imaging import model_download

    gone = model_download.missing()
    if not gone:
        return "description models: present"
    return f"description models: {len(gone)} file(s) downloaded on first start"


CHECKS: tuple[tuple[str, Callable[[], str]], ...] = (
    ("faces", _faces), ("subjects", _subjects), ("vocabularies", _vocabularies),
    ("licences", _licences), ("qt", _qt_platform), ("worker", _worker), ("description models", _large_models),
)


def run(out: Callable[[str], None] = print) -> int:
    """Run every check; 0 when all pass (the description models only inform)."""
    failed = 0
    for name, check in CHECKS:
        try:
            out(f"ok    {check()}")
        except Exception as exc:  # noqa: BLE001 - report every failure, then the status
            failed += 1
            out(f"FAIL  {name}: {exc}")
    out("self-check passed" if not failed else f"self-check failed ({failed})")
    return 0 if not failed else 1
