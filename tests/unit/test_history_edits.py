"""Feature 017: edits in the undo history."""

from __future__ import annotations

from pathlib import Path

from laica.core.history import DecisionHistory
from laica.core.models import CropRect, EditChange, PhotoEdit
from laica.core.scanner import scan_folder
from laica.core.session_store import SessionStore
from tests.helpers.trees import Shot, make_tree


def test_apply_undo_redo_edits(tmp_path: Path) -> None:
    folder = make_tree(tmp_path / "shoot", [Shot("IMG_1"), Shot("IMG_2")])
    store = SessionStore(tmp_path / "db.sqlite3")
    session = store.open(folder, scan_folder(folder))
    history = DecisionHistory(store, session)
    seen: list[bool] = []
    history.on_edit_change = lambda _c, undo: seen.append(undo)
    crop = PhotoEdit(1, CropRect(0, 0, 0.5, 0.5))
    history.apply_edits(EditChange({"img_1": (PhotoEdit(), crop), "img_2": (PhotoEdit(), PhotoEdit(3))}))
    items = session.item_map()
    assert items["img_1"].edit == crop and store.load_edits(folder) == {"img_1": crop, "img_2": PhotoEdit(3)}
    history.undo()
    assert items["img_1"].edit == PhotoEdit() and store.load_edits(folder) == {}
    history.redo()
    assert items["img_2"].edit == PhotoEdit(3) and seen == [False, True, False]
