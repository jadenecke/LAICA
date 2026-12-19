"""Feature 017: photo edits in the catalog and in anonymous datasets."""

from __future__ import annotations

from pathlib import Path

from laica.core import anonymous
from laica.core.models import CropRect, PhotoEdit
from laica.core.scanner import scan_folder
from laica.core.session_store import SessionStore
from tests.helpers.trees import Shot, make_tree


def test_edits_round_trip_and_no_edit_removes_the_row(tmp_path: Path) -> None:
    folder = make_tree(tmp_path / "shoot", [Shot("IMG_1"), Shot("IMG_2")])
    store = SessionStore(tmp_path / "db.sqlite3")
    store.open(folder, scan_folder(folder))
    e = PhotoEdit(1, CropRect(0.1, 0.2, 0.5, 0.5))
    store.save_edits(folder, {"img_1": e, "img_2": PhotoEdit(3), "unknown": PhotoEdit(1)})
    assert store.load_edits(folder) == {"img_1": e, "img_2": PhotoEdit(3)}
    store.save_edits(folder, {"img_2": PhotoEdit()})
    assert store.load_edits(folder) == {"img_1": e}
    store.close()
    again = SessionStore(tmp_path / "db.sqlite3")
    assert again.load_edits(folder) == {"img_1": e}
    session = again.open(folder, scan_folder(folder))
    assert session.item_map()["img_1"].edit == e and session.item_map()["img_2"].edit.is_none


def test_anonymous_dataset_keeps_and_moves_edits(tmp_path: Path) -> None:
    folder = make_tree(tmp_path / "shoot", [Shot("IMG_1")])
    path = tmp_path / "vault" / anonymous.default_name()
    anonymous.create_dataset(path, folder)
    store = SessionStore(path, anonymous=True)
    store.open(folder, scan_folder(folder))
    store.save_edits(folder, {"img_1": PhotoEdit(2)})
    store.close()
    moved = folder.rename(tmp_path / "moved")
    anonymous.set_folder(path, moved)
    store = SessionStore(path, anonymous=True)
    assert store.load_edits(moved) == {"img_1": PhotoEdit(2)}
