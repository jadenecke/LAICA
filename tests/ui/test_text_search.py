"""Descriptions in the window (feature 010): the controller (T021), text search (T023), the
description line (T029), content names (T035) and similar photos (T036).

Synthetic descriptions are stored in the catalog before a folder is opened, with the photos'
real signatures; the models never run here (a fake text encoder answers searches).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from laica.core.descriptions import Vec
from laica.core.history import mark_change
from laica.core.models import Mark
from laica.core.scanner import scan_folder
from laica.core.text_search import NEUTRAL_PROMPT, prompt_for
from laica.ui.descriptions import DescriptionsController
from laica.ui.main_window import MainWindow
from tests.helpers.descriptions import (
    NEUTRAL,
    FakeTextEncoder,
    axis,
    photo,
    store_descriptions,
    toward,
)
from tests.helpers.makernotes import fuji, fuji_series
from tests.ui.conftest import open_and_wait, press

T0 = datetime(2026, 12, 1, 14, 0, 0)
_REAL_SUBMIT = DescriptionsController._submit  # noqa: SLF001
DOG = axis(7)
BEACH = axis(9)
ALT = Qt.KeyboardModifier.AltModifier


def photos(tmp_path: Path, n: int, step: timedelta = timedelta(minutes=1)) -> Path:
    return fuji_series(tmp_path / "f", [(f"IMG{i:03d}", T0 + i * step, fuji(), None) for i in range(n)])


def seed(window: MainWindow, folder: Path, rows: dict[int, tuple[Vec, str]]) -> list[str]:
    store = window.store
    store.set_setting("descriptions.enabled", "true")
    items = sorted(scan_folder(folder), key=lambda it: it.base_key)
    store.open(folder, items)
    store_descriptions(store, folder, {items[i].base_key: (items[i].signature, v, c) for i, (v, c) in rows.items()})
    dc = window.descriptions
    dc.reload_settings()
    dc.models_ok = True  # the models are not needed: results are stored, searches use a fake encoder
    if type(dc)._submit is _REAL_SUBMIT:  # noqa: SLF001 - unless a test records it
        dc._submit = lambda batch, prio, workers=1, part="all": None  # type: ignore[method-assign]  # noqa: SLF001 - never the real models
    dc.text_encoder = FakeTextEncoder({NEUTRAL_PROMPT: NEUTRAL, prompt_for("dog"): DOG, prompt_for("beach"): BEACH,
                                       "A dog on a beach": DOG})
    return [it.base_key for it in items]


def opened(qtbot, window: MainWindow, folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, folder)
    QApplication.processEvents()


def five(window: MainWindow, folder: Path) -> list[str]:
    """Two dog photos (one clearly better), two beach photos, one with nothing of either."""
    return seed(window, folder, {
        0: (photo(DOG, 0.25, 0.2, other=300), "A dog in a garden."),
        1: (photo(BEACH, 0.30, 0.2, other=301), "A beach at sunset."),
        2: (photo(DOG, 0.33, 0.2, other=302), "A dog running."),
        3: (photo(BEACH, 0.28, 0.2, other=303), "A beach with waves."),
        4: (photo(axis(20), 0.30, 0.2, other=304), "A red car."),
    })


def search(qtbot, window: MainWindow, text: str) -> None:  # noqa: ANN001
    window.text_search(text)
    qtbot.waitUntil(lambda: window.proxy.text_matches is not None or "No photos" in window.statusBar().currentMessage(),
                    timeout=5000)


def shown(window: MainWindow) -> list[str]:
    return window.proxy.visible_keys()


# -- T021: the controller ---------------------------------------------------------------------


def test_stored_descriptions_are_used_and_nothing_is_described_again(qtbot, window: MainWindow,  # noqa: ANN001
                                                                    tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    submitted: list[list[str]] = []
    monkeypatch.setattr(type(window.descriptions), "_submit",
                        lambda self, batch, prio, workers=1, part="all": submitted.append([it.base_key for it in batch]))
    folder = photos(tmp_path, 5)
    keys = five(window, folder)
    opened(qtbot, window, folder)
    window.descriptions.start()
    assert submitted == [] and len(window.descriptions.index) == 5
    assert window.descriptions.caption(keys[1]) == "A beach at sunset."


def test_missing_ones_are_queued_and_the_selected_photo_first(qtbot, window: MainWindow, tmp_path: Path,  # noqa: ANN001
                                                             monkeypatch: pytest.MonkeyPatch) -> None:
    from laica.imaging.prefetch import Priority

    submitted: list[tuple[list[str], Priority, int, str]] = []
    monkeypatch.setattr(type(window.descriptions), "_submit",
                        lambda self, batch, prio, workers=1, part="all": submitted.append(
                            ([it.base_key for it in batch], prio, workers, part)))
    folder = photos(tmp_path, 4)
    keys = seed(window, folder, {0: (DOG, "A dog.")})
    opened(qtbot, window, folder)
    submitted.clear()
    dc = window.descriptions
    dc.cpus, dc.last_input = 4, 0.0  # idle: 80 % of 4 cores = 3 threads
    dc.free_memory = lambda: 8_000_000_000
    _restart(dc)
    dc.start()
    assert submitted == [(keys[1:], Priority.ANALYSIS, 3, "vector")]  # one job in flight: vectors first
    assert dc.pending_count() == 3  # counted in the background-work box
    dc.prioritise(keys[3])
    assert submitted[-1] == ([keys[3]], Priority.BACKGROUND, 1, "all")


def _restart(dc: DescriptionsController) -> None:
    """Forget what was queued while the folder opened (the stub never answered it)."""
    dc._queue.clear()  # noqa: SLF001
    dc._text_queue.clear()  # noqa: SLF001
    dc._pending.clear()  # noqa: SLF001
    dc._pending_text.clear()  # noqa: SLF001
    dc._running = None  # noqa: SLF001


def _result(window: MainWindow, keys: list[str]) -> tuple[int, list[tuple[str, str, bytes, str, str]]]:
    """A full result (vector and sentences, as for the selected photo)."""
    from laica.core.descriptions import pack

    rows = []
    for k in keys:
        it = window.model.item(k)
        assert it is not None
        rows.append((k, it.signature, pack(BEACH), "A beach.", "A wide sandy beach."))
    return window._generation, rows  # noqa: SLF001


def _vectors(window: MainWindow, keys: list[str]) -> tuple[int, list[tuple[str, str, bytes | None, None, None]]]:
    """A first-pass result: vectors only."""
    from laica.core.descriptions import pack

    return window._generation, [(k, window.model.item(k).signature, pack(BEACH), None, None)  # type: ignore[union-attr]  # noqa: SLF001
                                for k in keys]


def _sentences(window: MainWindow, keys: list[str]) -> tuple[int, list[tuple[str, str, None, str, str]]]:
    """A second-pass result: sentences only."""
    return window._generation, [(k, window.model.item(k).signature, None, "A beach.", "A wide sandy beach.")  # type: ignore[union-attr]  # noqa: SLF001
                                for k in keys]


def test_vectors_of_all_photos_first_then_their_sentences(qtbot, window: MainWindow, tmp_path: Path,  # noqa: ANN001
                                                          monkeypatch: pytest.MonkeyPatch) -> None:
    import time

    submitted: list[tuple[list[str], int, str]] = []
    monkeypatch.setattr(type(window.descriptions), "_submit",
                        lambda self, batch, prio, workers=1, part="all": (
                            submitted.append(([it.base_key for it in batch], workers, part)),
                            self._batches.__setitem__(batch[0].base_key, [it.base_key for it in batch])))
    folder = photos(tmp_path, 6)
    keys = seed(window, folder, {})
    opened(qtbot, window, folder)
    submitted.clear()
    dc = window.descriptions
    regroups: list[int] = []
    monkeypatch.setattr(window, "request_regroup", lambda: regroups.append(1))
    dc.cpus = 5  # idle: 4 threads
    dc.free_memory = lambda: None
    dc.last_input = time.monotonic()  # the user is active: one thread
    _restart(dc)
    dc.start()
    assert submitted == [(keys[:4], 1, "vector")]  # VECTOR_BATCH photos per thread
    dc.on_result(("describe", keys[0]), _vectors(window, keys[:4]))
    assert submitted[-1] == (keys[4:], 1, "vector") and regroups == []
    assert keys[0] in dc.index and dc.caption(keys[0]) is None  # a vector, no sentence yet
    dc.on_result(("describe", keys[4]), _vectors(window, keys[4:]))
    assert regroups == [1]  # every vector known: the day is regrouped
    assert submitted[-1] == ([keys[0]], 1, "caption")  # still active: one photo's sentences
    dc.last_input = time.monotonic() - 10  # idle now
    dc.on_result(("describe", keys[0]), _sentences(window, [keys[0]]))
    assert dc.caption(keys[0]) == "A beach." and dc.detail(keys[0]) == "A wide sandy beach."
    assert submitted[-1] == (keys[1:5], 4, "caption")
    dc.on_result(("describe", keys[1]), _sentences(window, keys[1:5]))
    dc.on_result(("describe", keys[5]), _sentences(window, keys[5:]))
    assert len(submitted) == 5 and not dc.busy and regroups == [1]
    assert all(dc.index.captioned(k) for k in keys)
    from laica.core.descriptions import MODEL_ID

    dc.flush()  # written through the ordered persist queue: wait for it
    qtbot.waitUntil(lambda: {r[1] for r in window.store.load_descriptions(folder).values()} == {MODEL_ID}
                    and len(window.store.load_descriptions(folder)) == 6, timeout=5000)  # the vector rows completed


def test_a_folder_with_vectors_only_continues_with_the_sentences(qtbot, window: MainWindow,  # noqa: ANN001
                                                                 tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from laica.core.descriptions import VECTOR_MODEL_ID, pack

    submitted: list[tuple[list[str], str]] = []
    monkeypatch.setattr(type(window.descriptions), "_submit",
                        lambda self, batch, prio, workers=1, part="all": submitted.append(
                            ([it.base_key for it in batch], part)))
    folder = photos(tmp_path, 2)
    keys = seed(window, folder, {})
    items = {it.base_key: it for it in scan_folder(folder)}
    window.store.save_descriptions(folder, [(k, items[k].signature, VECTOR_MODEL_ID, pack(DOG), "", "") for k in keys])
    opened(qtbot, window, folder)
    dc = window.descriptions
    assert len(dc.index) == 2 and dc.caption(keys[1]) is None  # grouping and search can use them at once
    assert dc.search_similar(keys[0]) is None and dc.search is not None
    submitted.clear()
    _restart(dc)
    dc.start()
    assert submitted and all(part == "caption" for _k, part in submitted)


def test_input_in_the_window_counts_as_activity(qtbot, window: MainWindow) -> None:  # noqa: ANN001
    window.descriptions.last_input = 0.0
    assert window.descriptions.user_idle()
    press(qtbot, window, Qt.Key.Key_Right)
    assert not window.descriptions.user_idle()


def test_idle_workers_are_80_percent_of_the_cores() -> None:
    from laica.ui.descriptions import idle_workers

    assert [idle_workers(n) for n in (1, 2, 4, 8, 10, 16)] == [1, 1, 3, 6, 8, 12]


def test_idle_workers_use_at_most_half_of_the_free_memory() -> None:
    from laica.ui.descriptions import idle_workers

    gb = 1_000_000_000
    assert idle_workers(8, 16 * gb) == 6  # plenty: the cores decide
    assert idle_workers(8, 1 * gb) == 2  # 500 MB = 2 photos of 200 MB
    assert idle_workers(16, 2 * gb) == 5
    assert idle_workers(8, 100_000_000) == 1  # always at least one
    assert idle_workers(8, None) == 6  # unknown: no memory limit


def test_switched_off_or_without_models_nothing_is_queued(qtbot, window: MainWindow, tmp_path: Path,  # noqa: ANN001
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    submitted: list[object] = []
    monkeypatch.setattr(type(window.descriptions), "_submit", lambda self, batch, prio, workers=1, part="all": submitted.append(batch))
    folder = photos(tmp_path, 3)
    seed(window, folder, {})
    opened(qtbot, window, folder)
    window.descriptions.models_ok = False
    window.descriptions.missing_noted = False
    submitted.clear()  # the selected photo was asked for while the folder opened
    window.descriptions.start()
    assert submitted == [] and "models are missing" in window.statusBar().currentMessage()
    window.descriptions.models_ok = True
    window.store.set_setting("descriptions.enabled", "false")
    window.descriptions.reload_settings()
    window.descriptions.start()
    assert submitted == []


# -- T023: text search -----------------------------------------------------------------------


def test_search_shows_matches_best_first_and_escape_clears(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, 5)
    keys = five(window, folder)
    opened(qtbot, window, folder)
    window.gallery.list.select_row(window.proxy.row_of(keys[4]) or 0)
    search(qtbot, window, "dog")
    assert shown(window) == [keys[2], keys[0]]
    assert window.gallery.list.current_key() == keys[2]
    assert "“dog” · 2 photos" in window.status.filter_label.text()
    press(qtbot, window, Qt.Key.Key_Escape)
    assert window.proxy.text_matches is None and shown(window) == keys
    assert window.descriptions.search is None


def test_no_match_leaves_the_gallery(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, 5)
    keys = five(window, folder)
    opened(qtbot, window, folder)
    search(qtbot, window, "zebra")
    assert window.proxy.text_matches is None and shown(window) == keys
    assert "No photos match “zebra”" in window.statusBar().currentMessage()


def test_search_combines_with_a_mark_filter_and_decisions_work(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, 5)
    keys = five(window, folder)
    opened(qtbot, window, folder)
    search(qtbot, window, "beach")
    assert shown(window) == [keys[1], keys[3]]
    assert window.session is not None and window.history is not None
    window.history.apply(mark_change(window.session, [keys[1]], Mark.KEEP))
    window._apply_filter(lambda: window.proxy.set_mark_filter(Mark.KEEP))  # noqa: SLF001
    assert shown(window) == [keys[1]]
    window._apply_filter(lambda: window.proxy.set_mark_filter(None))  # noqa: SLF001
    assert shown(window) == [keys[1], keys[3]] and window.proxy.text_matches is not None


def test_new_descriptions_rerun_the_search(qtbot, window: MainWindow, tmp_path: Path,  # noqa: ANN001
                                           monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(type(window.descriptions), "_submit", lambda self, batch, prio, workers=1, part="all": None)
    folder = photos(tmp_path, 5)
    keys = seed(window, folder, {0: (photo(DOG, 0.3, 0.2), "A dog.")})
    opened(qtbot, window, folder)
    search(qtbot, window, "dog")
    assert shown(window) == [keys[0]] and "4 not described yet" in window.status.filter_label.text()
    window.descriptions.store_results([(keys[3], photo(DOG, 0.35, 0.2, other=310), "A big dog.")])
    qtbot.waitUntil(lambda: shown(window) == [keys[3], keys[0]], timeout=3000)


def test_switched_off_says_so(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, 2)
    seed(window, folder, {})
    opened(qtbot, window, folder)
    window.set_descriptions_enabled(False)
    window.text_search("dog")
    assert "Describing photos is off" in window.statusBar().currentMessage()


def test_find_field_runs_a_text_search(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, 5)
    keys = five(window, folder)
    opened(qtbot, window, folder)
    window._find_override = ("dog", None)  # noqa: SLF001 - what the find field returns for free text
    window.find_person()
    qtbot.waitUntil(lambda: window.proxy.text_matches is not None, timeout=5000)
    assert shown(window) == [keys[2], keys[0]]


# -- T029: the description line ----------------------------------------------------------------


def test_sidebar_shows_the_sentence_and_words_search(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, 5)
    keys = five(window, folder)
    opened(qtbot, window, folder)
    window.gallery.list.select_row(window.proxy.row_of(keys[1]) or 0)
    window.update_sidebar()
    sb = window.sidebar
    assert sb.description_text == "A beach at sunset." and sb.description_line.isVisibleTo(sb)
    assert 'href="beach"' in sb.description_line.text()
    sb.description_word.emit("beach")
    qtbot.waitUntil(lambda: window.proxy.text_matches is not None, timeout=5000)
    assert shown(window) == [keys[1], keys[3]]


def test_sidebar_says_describing_and_alt_d_searches_the_sentence(qtbot, window: MainWindow, tmp_path: Path,  # noqa: ANN001
                                                                 monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(type(window.descriptions), "_submit", lambda self, batch, prio, workers=1, part="all": None)
    folder = photos(tmp_path, 3)
    keys = seed(window, folder, {0: (photo(DOG, 0.3, 0.2), "A dog on a beach.")})
    opened(qtbot, window, folder)
    window.gallery.list.select_row(window.proxy.row_of(keys[1]) or 0)
    window.update_sidebar()
    assert window.sidebar.description_text == "Describing…"
    window.gallery.list.select_row(window.proxy.row_of(keys[0]) or 0)
    window.gallery.list.setFocus()
    press(qtbot, window, Qt.Key.Key_D, ALT)
    qtbot.waitUntil(lambda: window.proxy.text_matches is not None, timeout=5000)
    assert "A dog on a beach" in window.descriptions.text_encoder.calls  # type: ignore[union-attr]


def test_switched_off_hides_the_line(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, 2)
    keys = seed(window, folder, {0: (DOG, "A dog."), 1: (DOG, "A dog.")})
    opened(qtbot, window, folder)
    window.gallery.list.select_row(window.proxy.row_of(keys[0]) or 0)
    window.set_descriptions_enabled(False)
    window.update_sidebar()
    assert not window.sidebar.description_line.isVisibleTo(window.sidebar)


# -- T036: similar photos ---------------------------------------------------------------------


def test_alt_s_shows_similar_photos(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, 4)
    base = axis(50)
    keys = seed(window, folder, {0: (base, "A."), 1: (toward(base, 0.5, 60), "B."), 2: (toward(base, 0.95, 61), "C.")})
    opened(qtbot, window, folder)
    window.gallery.list.select_row(window.proxy.row_of(keys[0]) or 0)
    window.gallery.list.setFocus()
    press(qtbot, window, Qt.Key.Key_S, ALT)
    assert shown(window) == [keys[0], keys[2]]
    assert "Similar to IMG000" in window.status.filter_label.text()
    press(qtbot, window, Qt.Key.Key_Escape)
    assert window.proxy.text_matches is None
    window.gallery.list.select_row(window.proxy.row_of(keys[3]) or 0)
    window.gallery.list.setFocus()
    press(qtbot, window, Qt.Key.Key_S, ALT)
    assert "not described yet" in window.statusBar().currentMessage()


# -- T035: content names ----------------------------------------------------------------------


def _two_groups(window: MainWindow, keys: list[str], name: str | None = None) -> None:
    from laica.core.grouping import Grouping
    from laica.core.models import Group, GroupOrigin

    assert window.session is not None
    folder = window.grouping.groups[0].folder if window.grouping and window.grouping.groups else ""
    groups = [Group("g1", folder, name, GroupOrigin.SUGGESTED, tuple(keys[:2]), None),
              Group("g2", folder, None, GroupOrigin.SUGGESTED, tuple(keys[2:]), None)]
    window.show_grouping(Grouping(groups, window.session.items))


def test_groups_are_named_by_their_content(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, 4)
    keys = seed(window, folder, {0: (toward(BEACH, 0.95, 60), "A woman on a beach."),
                                 1: (toward(BEACH, 0.99, 61), "A beach at sunset."),
                                 2: (DOG, "A dog running in the snow."), 3: (DOG, "A dog running in the snow.")})
    opened(qtbot, window, folder)
    _two_groups(window, keys)
    g = window.grouping
    assert g is not None
    assert [g.display_name(x) for x in g.groups] == ["Beach at sunset", "Dog running in the snow"]
    from laica.core.export import plan_export

    assert window.session is not None
    plan = plan_export(window.session, g, tmp_path / "out")  # Finish folder names follow (FR-017)
    assert plan is not None


def test_user_names_stay_and_the_switch_turns_content_names_off(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, 4)
    keys = seed(window, folder, {i: (DOG, "A dog.") for i in range(4)})
    opened(qtbot, window, folder)
    _two_groups(window, keys, name="Mine")
    g = window.grouping
    assert g is not None and g.display_name(g.groups[0]) == "Mine" and g.display_name(g.groups[1]) == "Dog"
    window.store.set_setting("descriptions.group_names", "false")
    window.apply_setting("descriptions.group_names")
    g = window.grouping
    assert g is not None and g.display_name(g.groups[1]) == g.suggested_name(g.groups[1])


def test_no_content_name_until_every_photo_is_described(qtbot, window: MainWindow, tmp_path: Path,  # noqa: ANN001
                                                        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(type(window.descriptions), "_submit", lambda self, batch, prio, workers=1, part="all": None)
    folder = photos(tmp_path, 4)
    keys = seed(window, folder, {0: (DOG, "A dog."), 1: (DOG, "A dog."), 2: (BEACH, "A beach.")})
    opened(qtbot, window, folder)
    _two_groups(window, keys)
    g = window.grouping
    assert g is not None and g.display_name(g.groups[1]) == g.suggested_name(g.groups[1])
    window.descriptions.store_results([(keys[3], BEACH, "A beach.")])
    g = window.grouping
    assert g is not None and g.display_name(g.groups[1]) == "Beach"


def test_sidebar_shows_the_detailed_description_when_there_is_one(qtbot, window: MainWindow,  # noqa: ANN001
                                                                  tmp_path: Path) -> None:
    folder = photos(tmp_path, 2)
    keys = seed(window, folder, {0: (photo(DOG, 0.3, 0.2), "A dog."), 1: (photo(BEACH, 0.3, 0.2), "A beach.")})
    opened(qtbot, window, folder)
    window.descriptions.store_results([(keys[0], photo(DOG, 0.3, 0.2), "A dog.", "A brown dog lying on grass.")])
    window.gallery.list.select_row(window.proxy.row_of(keys[0]) or 0)
    window.update_sidebar()
    assert window.sidebar.description_text == "A brown dog lying on grass."
    window.gallery.list.select_row(window.proxy.row_of(keys[1]) or 0)
    window.update_sidebar()
    assert window.sidebar.description_text == "A beach."  # no detail: the sentence
    stored = window.store.load_descriptions(folder)
    assert stored[keys[0]][4] == "A brown dog lying on grass."
