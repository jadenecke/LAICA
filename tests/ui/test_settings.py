"""Settings in pages: every switch and default, applied at once (feature 009, walkthrough)."""

from __future__ import annotations

from pathlib import Path

from laica.ui.main_window import MainWindow
from laica.ui.settings_dialog import PAGES, SettingsDialog
from tests.ui.test_groups import grouped  # noqa: F401 - fixture


def _dialog(window: MainWindow) -> SettingsDialog:
    d = SettingsDialog(window, window.store, on_setting=window.apply_setting,
                       on_suggestions=window.suggestion_settings_changed)
    window.registry.attach(d)
    return d


def test_pages(qtbot, window: MainWindow) -> None:  # noqa: ANN001
    d = _dialog(window)
    assert [d.nav.item(i).text() for i in range(d.nav.count())] == list(PAGES)
    assert d.pages.count() == len(PAGES)
    d.nav.setCurrentRow(3)
    assert d.pages.currentIndex() == 3
    d.close()


def test_view_switches_apply_at_once(qtbot, grouped: MainWindow) -> None:  # noqa: ANN001, F811
    d = _dialog(grouped)
    d.type_badges.setChecked(False)
    assert not grouped.gallery.delegate.show_type_badges and not grouped.store.get_bool("view.type_badges")
    d.groups.setChecked(False)
    assert not grouped.model.groups_enabled
    d.groups.setChecked(True)
    assert grouped.model.groups_enabled
    d.sidebar.setChecked(False)
    assert grouped.sidebar.isHidden()
    d.key_hints.setChecked(False)
    assert not grouped.key_hints_on
    d.group_gallery.setChecked(True)
    assert grouped.gallery.list.group_rows
    d.group_gallery.setChecked(False)
    assert not grouped.gallery.list.group_rows
    d.mask_switch.setChecked(True)
    assert grouped.loupe.show_mask and grouped.compare.show_mask
    d.thumb_size.setValue(320)
    assert grouped.gallery.delegate.thumb_size == 320 and grouped.store.get_int("thumbnail_size") == 320
    d.close()


def test_group_gallery_needs_groups(qtbot, window: MainWindow) -> None:  # noqa: ANN001
    d = _dialog(window)  # no folder open: it cannot switch, and the box says so
    d.group_gallery.setChecked(True)
    assert not d.group_gallery.isChecked() and not window.store.get_bool("view.group_gallery")
    d.close()


def test_comparison_and_finish_defaults(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    d = _dialog(window)
    d.link_zoom.setChecked(False)
    assert not window.store.get_bool("compare.link_zoom")
    d.compare_stars.setCurrentIndex(2)
    assert window.store.get_int("compare.min_rating") == 3
    d.finish_trash.setChecked(False)
    d.finish_prefix.setChecked(False)
    assert not window.store.get_bool("finish.trash_on") and not window.store.get_bool("finish.prefix")
    assert window.store.get_bool("finish.export_on")
    d._set_target_parent(str(tmp_path))  # noqa: SLF001 - what "Choose…" does after the folder dialog
    assert window.store.get_setting("export.last_target_parent") == str(tmp_path)
    assert d.target_label.text() == str(tmp_path) and d.target_clear.isEnabled()
    d.target_clear.click()
    assert not window.store.get_setting("export.last_target_parent")
    assert d.target_label.text() == "Next to the shoot folder"
    d.close()


def test_reset_shows_the_defaults(qtbot, window: MainWindow) -> None:  # noqa: ANN001
    d = SettingsDialog(window, window.store, on_reset=window.apply_default_settings,
                       on_setting=window.apply_setting)
    d.finish_trash.setChecked(False)
    d.link_zoom.setChecked(False)
    d.thumb_size.setValue(384)
    d.reset_button.click()
    assert d.finish_trash.isChecked() and d.link_zoom.isChecked()
    assert d.thumb_size.value() == window.store.get_int("thumbnail_size") != 384
    d.close()


def test_description_switches(qtbot, window: MainWindow) -> None:  # noqa: ANN001
    d = _dialog(window)
    window.store.set_setting("descriptions.enabled", "true")
    d._reload()  # noqa: SLF001
    assert d.describe.isChecked() and d.group_names.isChecked()
    d.describe.setChecked(False)
    assert not window.store.get_bool("descriptions.enabled") and not window.descriptions.enabled
    d.group_names.setChecked(False)
    assert not window.store.get_bool("descriptions.group_names")
    d.close()
