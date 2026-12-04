"""Subjects and objects in the window (feature 007): T022, T029, T030, T039, T042.

Synthetic results (``SubjectInfo``, measurements, subject focus) are stored in the catalog before
a folder is opened, with the photos' real signatures; the models never run here.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from PySide6.QtWidgets import QApplication

from laica.core import quality as Q
from laica.core import subjects as S
from laica.core.models import SuggestionState, SuggestionStatus
from laica.core.scanner import scan_folder
from laica.core.subjects import SubjectInfo
from laica.ui.main_window import MainWindow
from tests.helpers import quality_images as q
from tests.helpers.makernotes import fuji, fuji_series
from tests.helpers.subject_infos import named_subject, obj
from tests.ui.conftest import open_and_wait

T0 = datetime(2026, 12, 1, 14, 0, 0)
SUBJECT_BOX = (0.35, 0.3, 0.3, 0.4)
_SHARP = q.sharp_texture()
MEASURES = {
    "sharp": Q.pack(Q.measure(_SHARP)),
    "soft_subject": Q.pack(Q.measure(q.soft_area(_SHARP, SUBJECT_BOX))),
}


def photos(tmp_path: Path, n: int, step: timedelta = timedelta(minutes=1)) -> Path:
    return fuji_series(tmp_path / "f", [(f"IMG{i:03d}", T0 + i * step, fuji(), None) for i in range(n)])


def seed(window: MainWindow, folder: Path, infos: dict[int, SubjectInfo], measures: dict[int, str] | None = None,
         focus: dict[int, float] | None = None, level: str = "cautious") -> list[str]:
    store = window.store
    store.set_setting("subjects.enabled", "true")
    store.set_setting("rejects.level", level)
    items = sorted(scan_folder(folder), key=lambda it: it.base_key)
    store.open(folder, items)
    store.save_subjects(folder, [(it.base_key, it.signature, S.SUBJECTS_VERSION,
                                  S.pack(infos.get(i, SubjectInfo()))) for i, it in enumerate(items)])
    if measures is not None:
        store.save_qualities(folder, [(it.base_key, it.signature, Q.QUALITY_VERSION,
                                       MEASURES[measures.get(i, "sharp")]) for i, it in enumerate(items)])
    if focus:
        store.save_subject_focus(folder, [(items[i].base_key, items[i].signature, f) for i, f in focus.items()])
    window.subjects.reload_settings()
    window.rejects.reload_settings()
    return [it.base_key for it in items]


def opened(qtbot, window: MainWindow, folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, folder)
    QApplication.processEvents()


def dog() -> SubjectInfo:
    return named_subject("dog", SUBJECT_BOX)


# -- US1: subject out of focus for any subject (T022) -------------------------------------------


def test_soft_subject_is_suggested_with_its_name(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, 3)
    keys = seed(window, folder, {0: dog(), 1: dog(), 2: dog()}, {0: "soft_subject", 1: "soft_subject"},
                focus={0: 0.1, 1: 0.8})
    opened(qtbot, window, folder)
    window.rejects.recompute()
    e = window.rejects.entries.get(keys[0])
    assert e is not None and [h.reason.value for h in e.hits] == ["SUBJECT_SOFT"]
    assert "subject (dog) is soft" in e.hits[0].detail
    assert keys[1] not in window.rejects.entries  # the subject itself is sharp
    assert keys[2] not in window.rejects.entries  # a sharp photo
    assert window._subject_detail(keys[0]) is not None  # noqa: SLF001 - "Show why" outlines the subject
    assert window._subject_detail(keys[1]) is None  # noqa: SLF001


def test_subject_focus_is_requested_and_stored(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, 1)
    [key] = seed(window, folder, {0: dog()}, {0: "soft_subject"})
    opened(qtbot, window, folder)
    window.rejects.recompute()
    assert key not in window.rejects.entries  # waits for the subject's own focus
    qtbot.waitUntil(lambda: window.subjects.focus_of(key) is not None, timeout=15000)
    window._persist_queue.submit(lambda: None).result()  # noqa: SLF001
    assert key in window.store.load_subject_focus(folder)


def test_dismissed_photo_stays_dismissed(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, 1)
    [key] = seed(window, folder, {0: dog()}, {0: "soft_subject"}, focus={0: 0.1})
    it = scan_folder(folder)[0]
    window.store.save_suggestion_states(folder, {key: SuggestionState(SuggestionStatus.DISMISSED, ("SUBJECT_SOFT",),
                                                                      it.signature)})
    opened(qtbot, window, folder)
    window.subjects.store_results([(key, dog())])  # new subject results arrive
    window.rejects.recompute()
    assert key not in window.rejects.entries


def test_subjects_switched_off_change_nothing(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, 1)
    [key] = seed(window, folder, {0: dog()}, {0: "soft_subject"}, focus={0: 0.1})
    window.store.set_setting("subjects.enabled", "false")
    opened(qtbot, window, folder)
    window.rejects.recompute()
    assert window.subjects.info(key) is None
    assert key not in window.rejects.entries


def test_objects_in_info(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, 1)
    info = SubjectInfo((obj("dog", (0.1, 0.1, 0.3, 0.3)), obj("person", (0.5, 0.1, 0.1, 0.4)),
                        obj("person", (0.7, 0.1, 0.1, 0.4))))
    [key] = seed(window, folder, {0: info})
    opened(qtbot, window, folder)
    assert window.subjects.describe(key) == "Objects: 2 × person, dog"
