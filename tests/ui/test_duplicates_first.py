"""Feature 017 (US6): the duplicate check runs first; duplicates are not analysed until the
suggestion is taken back (contracts/analysis-order.md)."""

from __future__ import annotations

import shutil
from collections.abc import Hashable
from datetime import datetime
from pathlib import Path
from typing import Any

from laica.ui.main_window import MainWindow
from tests.helpers.raw_fixtures import ExifInfo, write_jpeg
from tests.helpers.scenes import scene
from tests.ui.conftest import open_and_wait

ANALYSES = {"quality", "face", "subjects", "describe", "pano"}


def _folder(tmp_path: Path) -> Path:
    folder = tmp_path / "shoot"
    folder.mkdir()
    exif = ExifInfo(capture_time=datetime(2026, 5, 17, 14, 30, 5))
    write_jpeg(folder / "DSCF0001.JPG", exif=exif, image=scene("bird", 3).resize((600, 400)))
    write_jpeg(folder / "DSCF0002.JPG", exif=exif, image=scene("person", 4).resize((600, 400)))
    shutil.copy(folder / "DSCF0001.JPG", folder / "copy.jpg")
    return folder


def _record(window: MainWindow) -> list[str]:
    kinds: list[str] = []
    submit = window.jobs.submit

    def spy(key: Hashable, *args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
        if isinstance(key, tuple) and key and isinstance(key[0], str):
            kinds.append(key[0])
        return submit(key, *args, **kwargs)

    window.jobs.submit = spy  # type: ignore[method-assign]
    return kinds


def test_duplicates_first_and_copies_not_analysed(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = _folder(tmp_path)
    window.store.set_setting("rejects.level", "normal")
    window.store.set_setting("rejects.off", "")
    kinds = _record(window)
    open_and_wait(qtbot, window, folder)
    qtbot.waitUntil(lambda: window.duplicates.done and "dscf0002" in window.rejects.measures, timeout=30000)
    assert window.duplicates.copy_of == {"copy": "dscf0001"}
    first_analysis = min(i for i, k in enumerate(kinds) if k in ANALYSES)
    assert "dups" in kinds and max(i for i, k in enumerate(kinds) if k == "dups") < first_analysis
    assert window.analysis_excluded() == {"copy"}
    qtbot.wait(300)
    assert "copy" not in window.rejects.measures and "dscf0001" in window.rejects.measures
    # Taken back ("not a duplicate"): analysed now.
    window.gallery.list.setFocus()
    row = window.proxy.row_of("copy")
    assert row is not None
    window.gallery.list.select_row(row)
    window.dismiss_suggestions()
    assert window.analysis_excluded() == set()
    qtbot.waitUntil(lambda: "copy" in window.rejects.measures, timeout=30000)


def test_detection_off_analyses_everything(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = _folder(tmp_path)
    window.store.set_setting("rejects.level", "normal")  # the fixture keeps COPY off
    open_and_wait(qtbot, window, folder)
    qtbot.waitUntil(lambda: {"dscf0001", "dscf0002", "copy"} <= set(window.rejects.measures), timeout=30000)
    assert window.analysis_excluded() == set()
