"""Face crops for display (feature 005): dark faces are brightened so they can be judged."""

from __future__ import annotations

from PySide6.QtGui import QImage

DARK_FACE = 0.33  # mean brightness below which a face crop is brightened for display


def face_image(crop: bytes | None) -> QImage:
    """A face crop for display; dark faces are brightened (levels stretched, then a gentle gamma)
    so they can be judged. Only the picture on screen changes, never the stored crop."""
    import numpy as np
    from PIL import Image

    img = QImage.fromData(crop) if crop else QImage()
    if img.isNull():
        return img
    try:
        import io

        arr = np.asarray(Image.open(io.BytesIO(crop)).convert("RGB"), dtype=np.float32) / 255.0  # type: ignore[arg-type]
    except Exception:  # noqa: BLE001 - show the crop as it is
        return img
    lum = arr @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    mean = float(lum.mean())
    if mean >= DARK_FACE:
        return img
    lo, hi = (float(v) for v in np.percentile(lum, (1, 99.5)))
    if hi - lo > 0.05:
        arr = np.clip((arr - lo) / (hi - lo), 0.0, 1.0)
    m = float((arr @ np.array([0.299, 0.587, 0.114], dtype=np.float32)).mean())
    if 0.0 < m < 0.42:
        arr = np.power(arr, np.log(0.45) / np.log(m))
    out = np.ascontiguousarray((np.clip(arr, 0.0, 1.0) * 255).astype(np.uint8))
    h, w, _ = out.shape
    return QImage(out.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy()
