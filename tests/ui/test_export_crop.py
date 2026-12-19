"""Feature 017 (US3, US4): Finish writes the cropped JPEG and the crop sidecar; flat export."""

from __future__ import annotations

from pathlib import Path

from PIL import Image
from PySide6.QtCore import Qt

from laica.core.models import CropRect, FileRole, Mark, PhotoEdit
from laica.ui.main_window import MainWindow
from tests.helpers.files import hash_tree
from tests.helpers.trash import RecordingTrash
from tests.ui.conftest import press
from tests.ui.test_finish_dialog import _dialog, _mark, _opened, _run

ALT = Qt.KeyboardModifier.AltModifier
CROP = CropRect(0.25, 0.25, 0.5, 0.5)


def _pick(window: MainWindow) -> tuple[str, str]:
    """A JPEG+RAW photo without its own sidecar, and a RAW-only photo."""
    pair = next(it for it in window.model.items if it.jpeg_files and it.raw_files
                and not any(f.role is FileRole.SIDECAR for f in it.files))
    raw_only = next(it for it in window.model.items if it.raw_files and not it.jpeg_files)
    return pair.base_key, raw_only.base_key


def test_finish_writes_cropped_jpegs_and_sidecars(qtbot, window: MainWindow, sample_folder: Path,  # noqa: ANN001
                                                 tmp_path: Path) -> None:
    _opened(qtbot, window, sample_folder)
    qtbot.waitUntil(lambda: window.metadata_settled, timeout=20000)
    pair, raw_only = _pick(window)
    before = hash_tree(sample_folder)
    window.apply_edit({pair: PhotoEdit(0, CROP), raw_only: PhotoEdit(1, CROP)}, "Crop")
    _mark(window, [pair, raw_only], Mark.KEEP)
    target = tmp_path / "out"
    d = _dialog(window, RecordingTrash(), target)
    assert d.plan is not None and d.plan.export is not None
    assert d.plan.export.extras_count("jpg") == 1 and d.plan.export.extras_count("xmp") == 2
    assert "1 cropped image" in d.export_panel.extras_label.text()
    _run(qtbot, d)
    crops = sorted(target.rglob("*_crop.jpg"))
    xmps = sorted(target.rglob("*.xmp"))
    assert len(crops) == 1 and len(xmps) == 2  # the RAW-only photo: its sidecar only
    # The originals are moved unchanged (names carry the date-number prefix).
    from hashlib import sha256

    moved = {sha256(p.read_bytes()).hexdigest(): p for p in target.rglob("*") if p.is_file()}
    mine = [d for name, d in before.items() if Path(name).name.split(".")[0].lower() in (pair, raw_only)]
    assert mine and all(d in moved for d in mine)
    pair_crop = crops[0]
    assert pair in pair_crop.name.lower()
    jpeg = next(p for p in moved.values() if p.name.lower().endswith(f"{pair}.jpg"))
    with Image.open(pair_crop) as im, Image.open(jpeg) as src:
        w, h = src.size
        assert abs(im.size[0] - w / 2) <= 1 and abs(im.size[1] - h / 2) <= 1



def test_flat_switch_exports_into_the_target_itself(qtbot, window: MainWindow, sample_folder: Path,  # noqa: ANN001
                                                     tmp_path: Path) -> None:
    _opened(qtbot, window, sample_folder)
    keys = [it.base_key for it in window.model.items]
    _mark(window, keys[:4], Mark.KEEP)
    target = tmp_path / "flat"
    d = _dialog(window, RecordingTrash(), target, focus="export")
    was = d.export_panel.flat
    press(qtbot, window, Qt.Key.Key_F, ALT)
    assert d.export_panel.flat is not was and window.store.get_bool("finish.flat") is d.export_panel.flat
    if not d.export_panel.flat:
        press(qtbot, window, Qt.Key.Key_F, ALT)
    assert d.plan is not None and d.plan.export is not None and d.plan.export.flat
    _run(qtbot, d)
    assert target.is_dir() and not [p for p in target.iterdir() if p.is_dir()]
    assert len([p for p in target.iterdir() if p.suffix.upper() in (".JPG", ".DNG")]) >= 4
