"""The image-and-text model for feature 010 (research R1): OpenCLIP ViT-B/32 (DataComp-XL, MIT),
exported by ``tests/tools/export_clip.py`` with 8-bit weights. ``image_vector`` places a photo
and ``text_vector`` an English text in the same 512-dimensional space (L2-normalised); their dot
product says how well the text describes the photo. Runs through ONNX Runtime on the CPU (one
thread by default: the analysis must not compete with browsing). Nothing leaves the machine.
"""

from __future__ import annotations

import hashlib
import threading
from functools import lru_cache
from importlib import resources
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray
from PIL import Image

from laica.core.clip_tokens import ClipTokenizer
from laica.core.descriptions import normalise

IMAGE_FILE = "clip_vitb32_image.onnx"
TEXT_FILE = "clip_vitb32_text.onnx"
VOCAB_FILE = "clip_bpe_vocab.json"
MODEL_SHA256 = {
    IMAGE_FILE: "68f2b69ce979e8db40c437305831c1622fd2b581efadf70ff481da0d3e6a4211",
    TEXT_FILE: "aeb9b8586c7ea0c00fce5b16d5bd9bd7d88c12583389bd1d9787ad77aeb8aecf",
    VOCAB_FILE: "ff3506339c4b6f62b3f3474c47b7477fa817348a047c133179205c974330c4c1",
}
SIZE = 224
_MEAN = np.array([0.48145466, 0.4578275, 0.40821073], dtype=np.float32)
_STD = np.array([0.26862954, 0.26130258, 0.27577711], dtype=np.float32)


def models_dir() -> Path:
    """Where downloaded model files go (``imaging/model_download.py``): LAICA's own data folder."""
    from laica.platform.paths import app_data_dir

    return app_data_dir() / "models"


def model_path(name: str) -> Path:
    """The downloaded file when there is one (it replaces a missing or damaged bundled file),
    else the bundled one (``laica/models``)."""
    downloaded = models_dir() / name
    if downloaded.is_file():
        return downloaded
    return Path(str(resources.files("laica.models").joinpath(name)))


@lru_cache(maxsize=8)
def file_ok(name: str) -> bool:
    """The bundled file is intact (SHA-256 as in contracts/licenses.md)."""
    path = model_path(name)
    if not path.is_file():
        return False
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest() == MODEL_SHA256.get(name)


def available() -> bool:
    return all(file_ok(n) for n in (IMAGE_FILE, TEXT_FILE, VOCAB_FILE))


def cpu_session(path: Path, threads: int = 1) -> Any:
    import onnxruntime as ort

    opts = ort.SessionOptions()
    opts.log_severity_level = 3
    opts.intra_op_num_threads = threads
    opts.inter_op_num_threads = 1
    return ort.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])


def preprocess(img: Image.Image) -> NDArray[np.float32]:
    """Short side to 224 (bicubic), centre crop, CLIP mean / std, 1×3×224×224."""
    img = img.convert("RGB")
    w, h = img.size
    s = SIZE / min(w, h)
    img = img.resize((max(SIZE, round(w * s)), max(SIZE, round(h * s))), Image.Resampling.BICUBIC)
    w, h = img.size
    left, top = (w - SIZE) // 2, (h - SIZE) // 2
    img = img.crop((left, top, left + SIZE, top + SIZE))
    a = (np.asarray(img, dtype=np.float32) / 255.0 - _MEAN) / _STD
    return np.ascontiguousarray(a.transpose(2, 0, 1)[None])


class ClipModel:
    """Lazily created sessions; safe to call from several threads at once (ONNX Runtime sessions
    run concurrently; the lock only guards loading)."""

    def __init__(self, threads: int = 1) -> None:
        self.threads = threads
        self._lock = threading.Lock()
        self._image: Any = None
        self._text: Any = None
        self._tok: ClipTokenizer | None = None

    def image_vector(self, img: Image.Image) -> NDArray[np.float32]:
        x = preprocess(img)
        with self._lock:
            if self._image is None:
                self._image = cpu_session(model_path(IMAGE_FILE), self.threads)
        out = self._image.run(None, {"image": x})[0]
        return normalise(out)

    def text_vector(self, text: str) -> NDArray[np.float32]:
        with self._lock:
            if self._tok is None:
                self._tok = ClipTokenizer.from_file(model_path(VOCAB_FILE))
            if self._text is None:
                self._text = cpu_session(model_path(TEXT_FILE), self.threads)
            tok, session = self._tok, self._text
        out = session.run(None, {"tokens": np.array([tok.encode(text)], dtype=np.int64)})[0]
        return normalise(out)
