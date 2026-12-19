"""XMP sidecar with the crop for an exported RAW file (feature 017, contracts/export-extras.md).

Adobe Camera Raw fields: Lightroom and darktable's import apply the crop and orientation; other
programs read the rating at least. Pure; ``write`` never overwrites a file.
"""

from __future__ import annotations

import os
from pathlib import Path

from laica.core import edits
from laica.core.models import PhotoEdit

_TEMPLATE = """<x:xmpmeta xmlns:x="adobe:ns:meta/" x:xmptk="LAICA">
 <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
  <rdf:Description rdf:about=""
    xmlns:xmp="http://ns.adobe.com/xap/1.0/"
    xmlns:tiff="http://ns.adobe.com/tiff/1.0/"
    xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/"
    xmp:Rating="{rating}"
    tiff:Orientation="{orientation}"
    crs:HasCrop="{has_crop}"
    crs:CropLeft="{left:.6f}"
    crs:CropTop="{top:.6f}"
    crs:CropRight="{right:.6f}"
    crs:CropBottom="{bottom:.6f}"
    crs:CropAngle="0"
    crs:CropConstrainToWarp="0"/>
 </rdf:RDF>
</x:xmpmeta>
"""


def packet(edit: PhotoEdit, orientation: int, rating: int) -> str:
    """The sidecar's text for a photo with ``edit`` whose stored image has EXIF ``orientation``."""
    left, top, right, bottom, combined = edits.stored_crop(edit, orientation)
    return _TEMPLATE.format(rating=max(0, min(5, rating)), orientation=combined,
                            has_crop="True" if edit.crop is not None else "False",
                            left=left, top=top, right=right, bottom=bottom)


def write(path: Path, text: str) -> None:
    """Create ``path`` with ``text`` (UTF-8); FileExistsError if anything is there already."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
