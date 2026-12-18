"""Anonymous dataset files (feature 013, contracts/dataset-file.md)."""

from __future__ import annotations

from pathlib import Path

import pytest

from laica.core import anonymous
from laica.core.models import Mark
from laica.core.people_store import PeopleStore
from laica.core.scanner import scan_folder
from laica.core.session_store import SessionStore
from tests.helpers.trees import Shot, make_tree


def _dataset(tmp_path: Path) -> tuple[Path, Path]:
    folder = make_tree(tmp_path / "shoot", [Shot("IMG_1"), Shot("A/IMG_2")])
    path = tmp_path / "vault" / anonymous.default_name()
    anonymous.create_dataset(path, folder)
    return path, folder


def test_create_and_identify(tmp_path: Path) -> None:
    path, folder = _dataset(tmp_path)
    ident = anonymous.read_identity(path)
    assert ident.folder == folder.resolve() and ident.format == anonymous.FORMAT and not ident.newer
    assert "shoot" not in path.name  # the default name says nothing about the folder
    other = tmp_path / "other.sqlite3"
    SessionStore(other).close()  # a general catalog is no dataset
    for bad in (other, tmp_path / "missing.laica", folder / "IMG_1.JPG"):
        with pytest.raises(anonymous.NotADatasetError):
            anonymous.read_identity(bad)


def test_catalog_and_people_share_one_file_and_leave_no_companions(tmp_path: Path) -> None:
    path, folder = _dataset(tmp_path)
    store = SessionStore(path, anonymous=True)
    people = PeopleStore(path, embedded=True)
    session = store.open(folder, scan_folder(folder))
    store.set_mark(folder, ["a/img_2"], Mark.KEEP)
    people.set_setting("faces.consent", "given")
    assert {it.base_key for it in session.items} == {"img_1", "a/img_2"}
    store.close()
    people.close()
    assert sorted(p.name for p in path.parent.iterdir()) == [path.name]  # no -wal, -shm, -journal
    assert anonymous.read_identity(path).folder == folder.resolve()  # meta survives both stores
    again = SessionStore(path, anonymous=True)
    assert again.stored_marks(folder)["a/img_2"] == (Mark.KEEP, 0)
    again.close()


def test_settings_overlay_reads_general_but_never_writes_it(tmp_path: Path) -> None:
    general_path = tmp_path / "data" / "sessions.sqlite3"
    general = SessionStore(general_path)
    general.set_setting("thumbnail_size", "320")
    general.set_setting("recent.folders", '[{"path": "/secret", "opened": "2026-01-01T00:00:00"}]')
    general.set_setting("export.last_target_parent", "/secret/out")
    general.close()
    before = general_path.read_bytes()
    general = SessionStore(general_path)
    path, _folder = _dataset(tmp_path)
    store = SessionStore(path, anonymous=True, settings_from=general)
    assert store.get_setting("thumbnail_size") == "320"  # the user's setting as starting value
    assert store.get_setting("recent.folders") == "[]"  # folder settings never come over
    assert store.get_setting("export.last_target_parent") == ""
    store.set_setting("thumbnail_size", "200")
    assert store.get_setting("thumbnail_size") == "200" and general.get_setting("thumbnail_size") == "320"
    store.close()
    general.close()
    assert general_path.read_bytes() == before


def test_location_inside_the_folder_is_refused(tmp_path: Path) -> None:
    folder = make_tree(tmp_path / "shoot", [Shot("IMG_1"), Shot("A/IMG_2")])
    assert not anonymous.location_allowed(folder / "x.laica", folder)
    assert not anonymous.location_allowed(folder / "A" / "x.laica", folder)
    assert anonymous.location_allowed(tmp_path / "x.laica", folder)


def test_delete_removes_only_datasets(tmp_path: Path) -> None:
    path, folder = _dataset(tmp_path)
    anonymous.journal_path(path).write_bytes(b"leftover")
    anonymous.delete_dataset(path)
    assert not path.exists() and not anonymous.journal_path(path).exists()
    with pytest.raises(anonymous.NotADatasetError):
        anonymous.delete_dataset(folder / "IMG_1.JPG")
    assert (folder / "IMG_1.JPG").exists()


def test_replacing_a_dataset_starts_empty_and_never_replaces_other_files(tmp_path: Path) -> None:
    path, folder = _dataset(tmp_path)
    store = SessionStore(path, anonymous=True)
    store.open(folder, scan_folder(folder))
    store.set_mark(folder, ["img_1"], Mark.REJECT)
    store.close()
    anonymous.create_dataset(path, folder)
    fresh = SessionStore(path, anonymous=True)
    assert fresh.stored_marks(folder) == {}
    fresh.close()
    photo = folder / "IMG_1.JPG"
    with pytest.raises(anonymous.NotADatasetError):
        anonymous.create_dataset(photo, tmp_path)
    assert photo.stat().st_size > 0
