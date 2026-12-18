"""Feature 015 (US2): exact duplicates are suggested to remove, the original is not."""

from __future__ import annotations

import os
import shutil
from datetime import datetime
from pathlib import Path

from laica.core.rejects import Reason
from laica.ui.main_window import MainWindow
from tests.helpers.raw_fixtures import ExifInfo, write_jpeg
from tests.helpers.scenes import scene
from tests.ui.conftest import open_and_wait
from tests.unit.test_duplicates import _strip_exif


def test_copies_appear_as_duplicates_of_the_original(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = tmp_path / "shoot"
    (folder / "backup").mkdir(parents=True)
    exif = ExifInfo(capture_time=datetime(2026, 5, 17, 14, 30, 5))
    write_jpeg(folder / "DSCF0001.JPG", exif=exif, image=scene("bird", 3).resize((600, 400)))
    write_jpeg(folder / "DSCF0002.JPG", exif=exif, image=scene("person", 4).resize((600, 400)))
    shutil.copy(folder / "DSCF0001.JPG", folder / "backup" / "copy.jpg")  # other folder, other name
    _strip_exif(folder / "DSCF0001.JPG", folder / "stripped.jpg")
    os.utime(folder / "stripped.jpg", (1_000_000_000, 1_000_000_000))
    window.store.set_setting("rejects.level", "normal")
    window.store.set_setting("rejects.off", "")  # the fixture switches "Duplicate" off
    open_and_wait(qtbot, window, folder)
    qtbot.waitUntil(lambda: window.duplicates.copy_of and window.duplicates.pending_count() == 0, timeout=30000)
    assert window.duplicates.copy_of == {"backup/copy": "dscf0001", "stripped": "dscf0001"}
    entries = window.rejects.entries
    for key in ("backup/copy", "stripped"):
        assert entries[key].first is Reason.COPY
        assert "same picture as DSCF0001" in entries[key].hits[0].detail
    assert "dscf0001" not in entries or Reason.COPY not in entries["dscf0001"].reasons
    assert "dscf0002" not in window.duplicates.copy_of
    # Stored: reopening knows the hashes without reading the files again.
    open_and_wait(qtbot, window, folder)
    qtbot.waitUntil(lambda: bool(window.duplicates.copy_of), timeout=30000)
    assert window.duplicates.copy_of == {"backup/copy": "dscf0001", "stripped": "dscf0001"}
