"""Both description models of one process (feature 010): ``describe(img)`` gives the image vector
(CLIP), the English sentence and the detailed description (Florence-2); ``image_vector`` and
``sentences`` each half (the two passes, each model loaded only when needed); ``text_vector(text)``
the vector of a search text.
Created lazily, one instance per process (the analysis process describes, the window encodes
search texts). ``available()`` checks every bundled file's SHA-256 (contracts/licenses.md).
"""

from __future__ import annotations

import threading

from PIL import Image

from laica.core.descriptions import Vec
from laica.imaging import caption_model as cm
from laica.imaging import clip_model

_lock = threading.Lock()
_clip: clip_model.ClipModel | None = None
_caption: cm.CaptionModel | None = None

CAPTION_SHA256 = {
    cm.VISION_FILE: "ec0649c0307316190b6b91ffb4582c82bb3ed19202b66395990fe340c27c07e5",
    cm.EMBED_FILE: "8818c58a214e53bf7e22c48bb4674c2fa3112b9539c3ce4075a2eac797b1ef74",
    cm.ENCODER_FILE: "a0459867dc116e8e49f53073e368e45c21169d0b0dd7dc350abed06926e0d835",
    cm.DECODER_FILE: "7ffecf4dd98784308878fd52a7f95ed64f5ed025b4785f6f105450be8fe2be04",
    cm.VOCAB_FILE: "5562937c46a9caa8abe80f7734f516bbfc44199f1a016ea99047e29c83f38460",
}
clip_model.MODEL_SHA256.update(CAPTION_SHA256)


def available() -> bool:
    return clip_model.available() and all(clip_model.file_ok(n) for n in cm.FILES)


def _clip_model() -> clip_model.ClipModel:
    global _clip
    with _lock:
        if _clip is None:
            _clip = clip_model.ClipModel()
        return _clip


def _caption_model() -> cm.CaptionModel:
    global _caption
    with _lock:
        if _caption is None:
            _caption = cm.CaptionModel()
        return _caption


def image_vector(img: Image.Image) -> Vec:
    """The image vector only (first pass: grouping and search need nothing else)."""
    return _clip_model().image_vector(img)


def sentences(img: Image.Image) -> tuple[str, str]:
    """``(short caption, detailed description)`` only (second pass)."""
    return _caption_model().describe(img)


def describe(img: Image.Image) -> tuple[Vec, str, str]:
    """``(image vector, short caption, detailed description)``."""
    short, detail = sentences(img)
    return image_vector(img), short, detail


def text_vector(text: str) -> Vec:
    return _clip_model().text_vector(text)
