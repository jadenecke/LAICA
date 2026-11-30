"""Unrated filter and clickable filter chips (feature 003 US6, T030, research G14, FR-039–FR-041)."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import Qt

from laica.core.models import Mark
from laica.ui.gallery_model import GroupRole
from laica.ui.main_window import MainWindow
from tests.ui.conftest import open_and_wait, press
from tests.ui.test_groups import EXPECTED, grouped, shown_groups  # noqa: F401 - fixture

MOD = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier


def _decide(qtbot, window: MainWindow) -> list[str]:  # noqa: ANN001
    """Rows 0–2 rated 3, 1, 5; rows 0, 1 rejected; row 2 kept; the rest unrated and unmarked."""
    window.store.set_setting("auto_advance", "false")
    keys = window.proxy.visible_keys()
    for row, (mark_key, rating_key) in enumerate([(Qt.Key.Key_X, Qt.Key.Key_3), (Qt.Key.Key_X, Qt.Key.Key_1),
                                                  (Qt.Key.Key_P, Qt.Key.Key_5)]):
        window.gallery.list.select_row(row)
        press(qtbot, window, mark_key)
        press(qtbot, window, rating_key)
    return keys


@pytest.fixture
def decided(qtbot, window: MainWindow, sample_folder: Path) -> tuple[MainWindow, list[str]]:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    return window, _decide(qtbot, window)


def test_unrated_filter_by_key(qtbot, decided) -> None:  # noqa: ANN001
    window, keys = decided
    total = window.proxy.rowCount()
    press(qtbot, window, Qt.Key.Key_4, MOD)
    assert window.proxy.unrated_only
    assert window.proxy.visible_keys() == keys[3:]
    assert len(window.proxy.visible_keys()) == total - 3
    assert "Unrated" in window.sidebar.filter_label.text()


def test_unrated_and_min_rating_exclude_each_other(qtbot, decided) -> None:  # noqa: ANN001
    window, keys = decided
    press(qtbot, window, Qt.Key.Key_4, MOD)
    press(qtbot, window, Qt.Key.Key_3, SHIFT)
    assert not window.proxy.unrated_only and window.proxy.min_rating == 3
    assert window.proxy.visible_keys() == [keys[0], keys[2]]
    press(qtbot, window, Qt.Key.Key_4, MOD)
    assert window.proxy.unrated_only and window.proxy.min_rating == 0


def test_unrated_combines_with_a_mark_filter(qtbot, decided) -> None:  # noqa: ANN001
    window, keys = decided
    window.gallery.list.select_row(4)
    press(qtbot, window, Qt.Key.Key_P)  # kept, no stars
    press(qtbot, window, Qt.Key.Key_4, MOD)
    press(qtbot, window, Qt.Key.Key_1, MOD)
    assert window.proxy.visible_keys() == [keys[4]]


@pytest.mark.parametrize(("chip", "check"), [
    ("Kept", lambda w: w.proxy.mark_filter is Mark.KEEP),
    ("Rejected", lambda w: w.proxy.mark_filter is Mark.REJECT),
    ("Unmarked", lambda w: w.proxy.mark_filter is Mark.NONE),
    ("Unrated", lambda w: w.proxy.unrated_only),
    ("★3", lambda w: w.proxy.min_rating == 3),
])
def test_chips_apply_and_highlight(decided, chip: str, check) -> None:  # noqa: ANN001
    window, _keys = decided
    button = window.sidebar.filter_chips[chip]
    assert button.focusPolicy() == Qt.FocusPolicy.NoFocus
    button.click()
    assert check(window)
    assert button.isChecked()
    assert sum(b.isChecked() for b in window.sidebar.filter_chips.values()) == 1
    button.click()  # clicking the active chip switches it off
    assert not window.proxy.active and not button.isChecked()


def test_clear_chip_and_escape(qtbot, decided) -> None:  # noqa: ANN001
    window, _keys = decided
    total = window.proxy.rowCount()
    window.sidebar.filter_chips["Rejected"].click()
    window.sidebar.filter_chips["★1"].click()
    assert window.proxy.rowCount() == 2
    window.sidebar.filter_chips["Clear"].click()
    assert window.proxy.rowCount() == total and not window.proxy.active
    press(qtbot, window, Qt.Key.Key_4, MOD)
    window.gallery.list.setFocus()
    press(qtbot, window, Qt.Key.Key_Escape)
    assert window.proxy.rowCount() == total
    assert not window.sidebar.filter_box.isHidden()  # the filter section is always there
    assert not any(b.isChecked() for b in window.sidebar.filter_chips.values())


def test_groups_without_shown_photos_are_hidden(qtbot, grouped: MainWindow) -> None:  # noqa: ANN001, F811
    grouped.store.set_setting("auto_advance", "false")
    for key in ("a_0001", "d_0002"):
        grouped.gallery.list.select_row(grouped.proxy.row_of(key) or 0)
        press(qtbot, grouped, Qt.Key.Key_P)
    press(qtbot, grouped, Qt.Key.Key_1, MOD)  # kept only
    assert shown_groups(grouped) == [("a_0001",), ("d_0002",)]
    info = grouped.proxy.index(0, 0).data(GroupRole)
    assert info.size == len(EXPECTED[0])  # still the whole group's band and name
