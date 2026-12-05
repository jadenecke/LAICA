"""Preview loading (contracts/core-api.md, research R3/R4).

The paired JPEG first; otherwise the largest JPEG preview embedded in the RAW. JPEGs are decoded
with Pillow's draft mode (libjpeg DCT scaling), so thumbnails are cheap. No full RAW processing
happens here (see ``raw_develop`` for the opt-in zoom path).

Thread-safe, and no side effects on disk.
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

from laica.core.models import FileRole, Item, PreviewState

Image.MAX_IMAGE_PIXELS = 400_000_000  # large camera files are legitimate

_TRANSPOSE = {
    2: [Image.Transpose.FLIP_LEFT_RIGHT],
    3: [Image.Transpose.ROTATE_180],
    4: [Image.Transpose.FLIP_TOP_BOTTOM],
    5: [Image.Transpose.TRANSPOSE],
    6: [Image.Transpose.ROTATE_270],
    7: [Image.Transpose.TRANSVERSE],
    8: [Image.Transpose.ROTATE_90],
}


@dataclass
class PreviewImage:
    image: Image.Image  # RGB, oriented upright
    width: int
    height: int
    is_full_resolution: bool
    source_width: int  # natural (oriented) size of the source before scaling
    source_height: int


@dataclass
class PreviewFailure:
    state: PreviewState  # NO_PREVIEW or ERROR
    message: str


def _apply_orientation(img: Image.Image, orientation: int) -> Image.Image:
    for op in _TRANSPOSE.get(orientation, []):
        img = img.transpose(op)
    return img


def _oriented_size(size: tuple[int, int], orientation: int) -> tuple[int, int]:
    w, h = size
    return (h, w) if orientation in (5, 6, 7, 8) else (w, h)


def _load_jpeg_file(path: Path, max_edge: int | None, orientation: int) -> tuple[Image.Image, tuple[int, int]]:
    with Image.open(path) as im:
        im_orientation = im.getexif().get(0x0112)
        o = int(im_orientation) if im_orientation else orientation
        natural = _oriented_size(im.size, o)
        if max_edge:
            im.draft("RGB", (max_edge, max_edge))
        img = _apply_orientation(im.convert("RGB"), o)
    if max_edge and max(img.size) > max_edge:
        img.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
    return img, natural


def _load_raw_preview(path: Path, max_edge: int | None, orientation: int) -> tuple[Image.Image, tuple[int, int]] | PreviewFailure:
    import rawpy

    try:
        with rawpy.imread(str(path)) as raw:
            thumb = raw.extract_thumb()
    except (rawpy.LibRawNoThumbnailError, rawpy.LibRawUnsupportedThumbnailError):
        return PreviewFailure(PreviewState.NO_PREVIEW, "This RAW file has no usable embedded preview")
    except (rawpy.LibRawFileUnsupportedError, rawpy.LibRawIOError) as exc:
        return PreviewFailure(PreviewState.ERROR, f"Cannot read RAW file: {exc}")
    except rawpy.LibRawError as exc:
        return PreviewFailure(PreviewState.ERROR, f"Cannot read RAW file: {exc}")
    if thumb.format == rawpy.ThumbFormat.JPEG:
        with Image.open(io.BytesIO(thumb.data)) as im:
            im_orientation = im.getexif().get(0x0112)
            o = int(im_orientation) if im_orientation else orientation
            natural = _oriented_size(im.size, o)
            if max_edge:
                im.draft("RGB", (max_edge, max_edge))
            img = _apply_orientation(im.convert("RGB"), o)
    else:  # bitmap preview (numpy array, already oriented by LibRaw)
        img = Image.fromarray(np.asarray(thumb.data)).convert("RGB")
        natural = img.size
    if max_edge and max(img.size) > max_edge:
        img.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
    return img, natural


def load_preview(item: Item, folder: Path, max_edge: int | None) -> PreviewImage | PreviewFailure:
    """Load the best available preview, scaled so its long edge is at most ``max_edge``.

    ``max_edge=None`` loads the source at its natural size.
    """
    if item.missing:
        return PreviewFailure(PreviewState.ERROR, "The files of this photo are no longer on disk")
    src = item.preview_source
    path = folder / src.name
    try:
        if src.role is FileRole.JPEG:
            loaded: tuple[Image.Image, tuple[int, int]] | PreviewFailure = _load_jpeg_file(
                path, max_edge, item.orientation
            )
        else:
            loaded = _load_raw_preview(path, max_edge, item.orientation)
    except FileNotFoundError:
        return PreviewFailure(PreviewState.ERROR, "File not found")
    except Exception as exc:  # noqa: BLE001 - corrupt data of any kind
        return PreviewFailure(PreviewState.ERROR, f"Cannot decode image: {exc}")
    if isinstance(loaded, PreviewFailure):
        return loaded
    img, natural = loaded
    full = (item.full_width, item.full_height)
    if full[0] and full[1]:
        is_full = natural[0] >= 0.98 * full[0] and natural[1] >= 0.98 * full[1]
    else:
        is_full = True
    return PreviewImage(
        image=img,
        width=img.width,
        height=img.height,
        is_full_resolution=is_full,
        source_width=natural[0],
        source_height=natural[1],
    )
