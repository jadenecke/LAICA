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


# -- US2: groups that follow the subject (T029) ---------------------------------------------------


def test_regrouping_uses_subject_signs(qtbot, window: MainWindow, tmp_path: Path, monkeypatch) -> None:  # noqa: ANN001
    import laica.ui.window.groups as mw  # where the regrouping calls suggest (feature 008 split)

    folder = photos(tmp_path, 3, step=timedelta(seconds=20))
    keys = seed(window, folder, {0: dog(), 1: named_subject("car", SUBJECT_BOX), 2: dog()})
    opened(qtbot, window, folder)
    signs = window.subject_signs()
    assert signs is not None and set(signs) == set(keys)
    assert signs[keys[1]] is not None and "car" in signs[keys[1]].weights
    seen: list[object] = []
    real = mw.suggest

    def spy(*a, **kw):  # noqa: ANN002, ANN003, ANN202
        seen.append(kw.get("subjects"))
        return real(*a, **kw)

    monkeypatch.setattr(mw, "suggest", spy)
    window.subjects.store_results([(keys[0], dog())])  # new results: groups are suggested again
    qtbot.waitUntil(lambda: bool(seen), timeout=5000)
    assert seen[-1] is not None and set(seen[-1]) == set(keys)  # type: ignore[arg-type]


def test_no_signs_when_switched_off(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, 2)
    seed(window, folder, {0: dog(), 1: dog()})
    window.store.set_setting("subjects.enabled", "false")
    opened(qtbot, window, folder)
    assert window.subject_signs() is None


# -- US3: see subjects and objects (T030) ---------------------------------------------------------


def _select(window: MainWindow, key: str) -> None:
    window.gallery.list.select_row(window.proxy.row_of(key))
    QApplication.processEvents()


def test_frames_show_subject_and_objects(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    from PySide6.QtCore import QPointF, Qt

    from tests.ui.conftest import press

    folder = photos(tmp_path, 2)
    info = SubjectInfo(dog().objects + (obj("bicycle", (0.7, 0.6, 0.2, 0.3)),), *(
        getattr(dog(), f) for f in ("clear", "box", "mask", "area", "contrast", "name")))
    keys = seed(window, folder, {0: info, 1: SubjectInfo()})
    opened(qtbot, window, folder)
    _select(window, keys[0])
    window.open_loupe()
    press(qtbot, window, Qt.Key.Key_F, Qt.KeyboardModifier.ShiftModifier)
    assert window.loupe.show_faces
    rect = window.loupe.image_rect()
    frames = window.loupe.object_rects(rect)
    assert [name for _r, name in frames] == ["dog", "bicycle"]
    bike = frames[1][0]
    assert abs(bike.x() - (rect.x() + 0.7 * rect.width())) < 1
    path = window.loupe.subject_path(keys[0], info)
    assert path is not None and path.contains(QPointF(0.5, 0.5)) and not path.contains(QPointF(0.05, 0.05))
    window.loupe.repaint()
    # Zoomed to 100 % and panned: the frames follow the photo's rectangle.
    window.loupe.set_scale(1.0)
    rect2 = window.loupe.image_rect()
    bike2 = window.loupe.object_rects(rect2)[1][0]
    assert abs(bike2.x() - (rect2.x() + 0.7 * rect2.width())) < 1
    window.loupe.repaint()
    assert window.sidebar.subjects_line.text() == "Subject: dog · Objects: bicycle, dog"
    press(qtbot, window, Qt.Key.Key_Escape)  # back to the gallery
    _select(window, keys[1])
    window.update_sidebar_subjects()
    assert window.sidebar.subjects_line.text() == "Nothing recognised"


def test_unnamed_subject_text(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    from tests.helpers.subject_infos import unnamed_subject

    folder = photos(tmp_path, 1)
    [key] = seed(window, folder, {0: unnamed_subject()})
    opened(qtbot, window, folder)
    assert window.subjects.describe(key) == "Subject: (outlined)"


# -- US4: find and filter by object (T039) --------------------------------------------------------


def _shown(window: MainWindow) -> set[str]:
    return {window.proxy.key_at(r) for r in range(window.proxy.rowCount())}


def test_find_and_filter_by_object(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    from laica.core.faces import FilterMode

    folder = photos(tmp_path, 4)
    with_dog = SubjectInfo((obj("dog", (0.1, 0.1, 0.3, 0.3)),))
    with_both = SubjectInfo((obj("dog", (0.1, 0.1, 0.3, 0.3)), obj("bicycle", (0.5, 0.5, 0.3, 0.3))))
    with_bike = SubjectInfo((obj("bicycle", (0.5, 0.5, 0.3, 0.3)),))
    keys = seed(window, folder, {0: with_dog, 1: with_both, 2: with_bike})
    opened(qtbot, window, folder)
    assert window.object_choices() == {"obj:bicycle": "bicycle — 2 photos", "obj:dog": "dog — 2 photos"}
    window._find_override = ("do", None)  # noqa: SLF001
    window.find_person()
    assert _shown(window) == {keys[0], keys[1]}
    window._find_override = ("bicycle", FilterMode.ALL)  # noqa: SLF001 - Shift+Enter: together
    window.find_person()
    assert _shown(window) == {keys[1]}
    window._find_override = ("dog", None)  # noqa: SLF001
    window.find_person()
    window._find_override = ("bicycle", FilterMode.ANY)  # noqa: SLF001 - Alt+Enter: either
    window.find_person()
    assert _shown(window) == {keys[0], keys[1], keys[2]}
    window.toggle_person_filter()
    assert len(_shown(window)) == 4
    window.toggle_person_filter()
    assert len(_shown(window)) == 3


def test_object_filter_is_fast(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    import time

    from laica.core.faces import PersonFilter

    folder = photos(tmp_path, 2)
    seed(window, folder, {0: SubjectInfo((obj("dog", (0.1, 0.1, 0.3, 0.3)),))})
    opened(qtbot, window, folder)
    flt = PersonFilter(frozenset({"obj:dog"}))
    infos = [SubjectInfo((obj("dog" if i % 3 else "cat", (0.1, 0.1, 0.3, 0.3)),)) for i in range(1000)]
    t = time.perf_counter()
    shown = sum(flt.matches(set(info.tokens())) for info in infos)
    assert time.perf_counter() - t < 1.0 and shown == 666  # SC-005


def test_closed_stack_with_the_object_in_one_frame_shows_once(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    from laica.core.models import Stack, StackKind, StackOrigin
    from laica.core.session_store import SessionStore

    folder = photos(tmp_path, 3, step=timedelta(seconds=1))
    keys = seed(window, folder, {1: SubjectInfo((obj("dog", (0.1, 0.1, 0.3, 0.3)),))})
    window.store.save_stacks(folder, [Stack("s1", SessionStore.key(folder), StackKind.EXPOSURE_BRACKET,
                                            (keys[0], keys[1]), keys[0], StackOrigin.USER)])
    opened(qtbot, window, folder)
    assert window.model.stack_of(keys[1]) is not None
    window._find_override = ("dog", None)  # noqa: SLF001
    window.find_person()
    assert _shown(window) == {keys[0]}  # the stack's tile, once


# -- switching off (FR-014, T042) ------------------------------------------------------------------


def test_switch_off_schedules_nothing_and_on_analyses(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, 2)
    opened(qtbot, window, folder)  # subjects are off in UI tests
    qtbot.waitUntil(lambda: window.grouping_settled, timeout=15000)
    assert not window.subjects.busy and window.subjects.infos == {}
    assert window.subject_signs() is None
    window.set_subjects_enabled(True)
    assert window.store.get_bool("subjects.enabled") and window.subjects.busy  # analysis queued
    qtbot.waitUntil(lambda: not window.subjects.busy, timeout=60000)
    assert set(window.subjects.infos) | window.subjects.unreadable == {it.base_key for it in window.model.items}
    window.set_subjects_enabled(False)
    assert window.subjects.info(next(iter(window.subjects.infos))) is None if window.subjects.infos else True
    assert window.subject_signs() is None


def test_focus_reasons_wait_for_the_subject(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    """The suggestions judge the subject, so "Blurred" waits until the photo's subject is known."""
    folder = photos(tmp_path, 1)
    store = window.store
    store.set_setting("subjects.enabled", "true")
    store.set_setting("rejects.level", "cautious")
    items = scan_folder(folder)
    store.open(folder, items)
    blurred = Q.pack(Q.measure(q.blurred(_SHARP, 8)))
    store.save_qualities(folder, [(items[0].base_key, items[0].signature, Q.QUALITY_VERSION, blurred)])
    window.subjects.reload_settings()
    window.rejects.reload_settings()
    window.subjects.start = lambda: None  # type: ignore[method-assign]  # no real analysis here
    opened(qtbot, window, folder)
    key = items[0].base_key
    window.rejects.recompute()
    assert key not in window.rejects.entries  # subject not known yet
    window.subjects.store_results([(key, SubjectInfo())])  # analysed: no clear subject
    window.rejects.recompute()
    e = window.rejects.entries.get(key)
    assert e is not None and [h.reason.value for h in e.hits] == ["BLURRED"]
