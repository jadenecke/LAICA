"""plan_removal (T050): FR-022–FR-024, data-model.md RemovalPlan and sidecar rules."""

from __future__ import annotations

from pathlib import Path

from laica.core.finalize import plan_removal
from laica.core.models import Mark
from laica.core.scanner import scan_folder
from laica.core.session_store import SessionStore
from tests.helpers.files import hash_tree, touch_files


def _session(store: SessionStore, folder: Path, names: list[str], rejects: list[str]):
    touch_files(folder, names, size=100)
    session = store.open(folder, scan_folder(folder))
    for it in session.items:
        if it.base_key in rejects:
            it.mark = Mark.REJECT
    return session


def _names(files) -> list[str]:
    return sorted(f.name for f in files)


def test_only_rejected_items_all_files_ticked(store: SessionStore, photo_dir: Path) -> None:
    s = _session(store, photo_dir, ["A.JPG", "A.CR3", "A.xmp", "B.JPG", "C.CR3"], rejects=["a", "c"])
    plan = plan_removal(s)
    assert [e.item_key for e in plan.entries] == ["a", "c"]
    assert _names(plan.entries[0].remove) == ["A.CR3", "A.JPG", "A.xmp"]
    assert plan.entries[0].keep == ()
    assert not plan.entries[0].partial
    assert (plan.item_count, plan.file_count, plan.total_bytes) == (2, 4, 400)
    assert plan.unmarked_count == 1


def test_untick_raw_keeps_raw_and_its_sidecar_and_shared_sidecar(store: SessionStore, photo_dir: Path) -> None:
    s = _session(store, photo_dir, ["I.JPG", "I.CR3", "I.CR3.xmp", "I.xmp"], rejects=["i"])
    plan = plan_removal(s, frozenset({"I.CR3"}))
    (e,) = plan.entries
    assert _names(e.remove) == ["I.JPG"]
    assert _names(e.keep) == ["I.CR3", "I.CR3.xmp", "I.xmp"]
    assert e.partial
    assert (plan.file_count, plan.total_bytes) == (1, 100)


def test_untick_jpeg_removes_raw_with_its_sidecar(store: SessionStore, photo_dir: Path) -> None:
    s = _session(store, photo_dir, ["I.JPG", "I.CR3", "I.CR3.xmp", "I.xmp"], rejects=["i"])
    (e,) = plan_removal(s, frozenset({"I.JPG"})).entries
    assert _names(e.remove) == ["I.CR3", "I.CR3.xmp"]
    assert _names(e.keep) == ["I.JPG", "I.xmp"]


def test_unticking_a_sidecar_keeps_it(store: SessionStore, photo_dir: Path) -> None:
    s = _session(store, photo_dir, ["I.JPG", "I.xmp"], rejects=["i"])
    (e,) = plan_removal(s, frozenset({"I.xmp"})).entries
    assert _names(e.remove) == ["I.JPG"]
    assert _names(e.keep) == ["I.xmp"]
    assert not e.partial  # only a sidecar is kept


def test_all_images_unticked_excludes_item(store: SessionStore, photo_dir: Path) -> None:
    s = _session(store, photo_dir, ["I.JPG", "I.CR3", "J.JPG"], rejects=["i", "j"])
    plan = plan_removal(s, frozenset({"I.JPG", "I.CR3"}))
    assert [e.item_key for e in plan.entries] == ["j"]


def test_new_id_per_call_and_empty_plan(store: SessionStore, photo_dir: Path) -> None:
    s = _session(store, photo_dir, ["A.JPG"], rejects=[])
    p1, p2 = plan_removal(s), plan_removal(s)
    assert p1.id != p2.id
    assert p1.entries == () and p1.file_count == 0 and p1.unmarked_count == 1


def test_planning_is_pure(store: SessionStore, photo_dir: Path) -> None:
    s = _session(store, photo_dir, ["A.JPG", "A.CR3"], rejects=["a"])
    before = hash_tree(photo_dir)
    plan_removal(s)
    plan_removal(s, frozenset({"A.CR3"}))
    assert hash_tree(photo_dir) == before


def test_plan_limited_to_keys(store: SessionStore, photo_dir: Path) -> None:
    """Feature 009: a group's finish plans only that group's rejects."""
    s = _session(store, photo_dir, ["A.JPG", "B.JPG", "C.JPG", "D.JPG"], rejects=["a", "c"])
    plan = plan_removal(s, only=frozenset({"c", "d"}))
    assert [e.item_key for e in plan.entries] == ["c"]
    assert plan.unmarked_count == 1
    assert [e.item_key for e in plan_removal(s, only=None).entries] == ["a", "c"]
