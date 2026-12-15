"""Fetch the description models (feature 010) when they are not on this computer.

The large ONNX files are not in git (each > 50 MB). LAICA offers to download the missing ones;
the download only starts when the user agrees (constitution I: an optional network action, off
until the user starts it). Nothing about the user's photos is sent: plain HTTPS GETs of fixed
public URLs. Each file is checked against its SHA-256 (``clip_model.MODEL_SHA256``) in memory
before it is written to LAICA's own data folder (``models_dir``); a broken or interrupted
download writes nothing.

- OpenCLIP ViT-B/32 (our 8-bit export, ``tests/tools/export_clip.py``): the LAICA release
  ``models-v1`` on GitHub.
- Florence-2-base int8 (``onnx-community/Florence-2-base`` on Hugging Face), pinned to a revision.
"""

from __future__ import annotations

import hashlib
import ssl
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO

from laica.imaging import caption_model as cm
from laica.imaging import clip_model

RELEASE = "https://github.com/jadenecke/LAICA/releases/download/models-v1/"
FLORENCE = ("https://huggingface.co/onnx-community/Florence-2-base/resolve/"
            "d59e079711c57174f29265539fb4cc9f0f335916/onnx/")
CHUNK = 1 << 20
TIMEOUT_S = 30


@dataclass(frozen=True)
class Source:
    name: str  # the file name in laica/models (or the user's models folder)
    url: str
    size: int  # bytes

    @property
    def sha256(self) -> str:
        return clip_model.MODEL_SHA256[self.name]


SOURCES: tuple[Source, ...] = (
    Source(clip_model.IMAGE_FILE, RELEASE + clip_model.IMAGE_FILE, 106_211_894),
    Source(clip_model.TEXT_FILE, RELEASE + clip_model.TEXT_FILE, 94_244_798),
    Source(cm.VISION_FILE, FLORENCE + "vision_encoder_int8.onnx", 93_788_211),
    Source(cm.EMBED_FILE, FLORENCE + "embed_tokens_int8.onnx", 39_390_496),
    Source(cm.ENCODER_FILE, FLORENCE + "encoder_model_int8.onnx", 43_651_493),
    Source(cm.DECODER_FILE, FLORENCE + "decoder_model_merged_int8.onnx", 98_177_854),
)


class DownloadError(Exception):
    """The download failed; the message is meant for the user."""


class Cancelled(Exception):
    pass


def missing() -> list[Source]:
    """The downloadable files that are not on this computer (or are damaged)."""
    import laica.imaging.description_models  # noqa: F401  (registers the caption SHA-256 values)

    return [s for s in SOURCES if not clip_model.file_ok(s.name)]


def total_bytes(sources: Sequence[Source]) -> int:
    return sum(s.size for s in sources)


def _ssl_context() -> ssl.SSLContext:
    """The operating system's certificates (Python's own may be missing, e.g. python.org macOS)."""
    try:
        import truststore

        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except Exception:  # noqa: BLE001  (any failure: fall back to Python's default)
        return ssl.create_default_context()


def _open(url: str) -> BinaryIO:
    req = urllib.request.Request(url, headers={"User-Agent": "LAICA"})
    response: Any = urllib.request.urlopen(req, timeout=TIMEOUT_S, context=_ssl_context())
    return response  # type: ignore[no-any-return]


def fetch(source: Source, progress: Callable[[int], None], cancelled: Callable[[], bool],
          opener: Callable[[str], BinaryIO] = _open) -> bytes:
    """The file's bytes, verified; ``progress(n)`` after each chunk of ``n`` bytes."""
    digest = hashlib.sha256()
    data = bytearray()
    try:
        with opener(source.url) as response:
            while True:
                if cancelled():
                    raise Cancelled
                chunk = response.read(CHUNK)
                if not chunk:
                    break
                digest.update(chunk)
                data += chunk
                progress(len(chunk))
                if len(data) > source.size:
                    raise DownloadError(f"{source.name} is larger than expected")
    except (OSError, ValueError) as exc:  # URLError, HTTPError, timeouts, TLS errors
        raise DownloadError(f"Could not download {source.name}: {getattr(exc, 'reason', exc)}") from exc
    if digest.hexdigest() != source.sha256:
        raise DownloadError(f"{source.name} arrived damaged (checksum differs)")
    return bytes(data)


def download(sources: Sequence[Source], progress: Callable[[int], None] = lambda _n: None,
             cancelled: Callable[[], bool] = lambda: False, dest: Path | None = None,
             opener: Callable[[str], BinaryIO] = _open) -> list[str]:
    """Download ``sources`` into ``dest`` (default: the user's models folder). Returns the names
    written. Raises ``DownloadError`` or ``Cancelled``; files already written stay (they are
    verified)."""
    target = dest if dest is not None else clip_model.models_dir()
    target.mkdir(parents=True, exist_ok=True)
    done: list[str] = []
    for source in sources:
        data = fetch(source, progress, cancelled, opener)
        with (target / source.name).open("wb") as f:  # verified before anything is written
            f.write(data)
        done.append(source.name)
    clip_model.file_ok.cache_clear()
    return done
