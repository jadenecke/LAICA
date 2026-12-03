"""Deletion leaves nothing behind (feature 005, T030; contracts/privacy-and-deletion.md, SC-005).

The raw bytes of ``people.sqlite3`` and its ``-wal`` / ``-shm`` files are scanned for the deleted
names, face descriptions and crops.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from laica.core.history import DecisionHistory
from laica.core.models import ExampleFace, Face, FaceState, PeopleChange
from laica.core.people_store import PeopleStore
from laica.core.session_store import SessionStore
from tests.helpers.face_vectors import faces, person, to_bytes
from tests.helpers.files import touch_files


def raw(store: PeopleStore) -> bytes:
    return b"".join(p.read_bytes() for p in sorted(store.path.parent.glob(store.path.name + "*")))


@pytest.fixture
def filled(tmp_path: Path) -> tuple[PeopleStore, dict[str, object]]:
    store = PeopleStore(tmp_path / "people.sqlite3")
    zelda, quentin = store.new_person("Zelda Quokka"), store.new_person("Quentin Xylo")
    store.save_persons([zelda, quentin])
    vz = [to_bytes(v) for v in faces(person(1), 3)]
    vq = [to_bytes(v) for v in faces(person(2), 3, seed=5)]
    crop_z, crop_q = b"\xff\xd8CROP-ZELDA-UNIQUE", b"\xff\xd8CROP-QUENTIN-UNIQUE"
    found = [Face(0, "/a", f"z{i}", "s", (0, 0, .1, .1), (0.,) * 10, .9, v, crop_z, FaceState.NAMED, zelda.id)
             for i, v in enumerate(vz)]
    found += [Face(0, "/a", f"q{i}", "s", (0, 0, .1, .1), (0.,) * 10, .9, v, crop_q, FaceState.NAMED, quentin.id)
              for i, v in enumerate(vq)]
    store.add_analysis("/a", [(f.item, "s", [f]) for f in found], 1)
    store.add_analysis("/b", [("x", "s", [Face(0, "/b", "x", "s", (0, 0, .1, .1), (0.,) * 10, .9, vz[0],
                                               crop_z, FaceState.NAMED, zelda.id)])], 1)
    store.set_examples(zelda.id, [ExampleFace(zelda.id, v) for v in vz])
    store.set_examples(quentin.id, [ExampleFace(quentin.id, v) for v in vq])
    data = {"zelda": zelda, "quentin": quentin, "vz": vz, "vq": vq, "crop_z": crop_z, "crop_q": crop_q}
    yield store, data
    store.close()


def test_delete_person_leaves_no_trace(filled: tuple[PeopleStore, dict[str, object]]) -> None:
    store, d = filled
    assert b"Zelda Quokka" in raw(store)
    counts = store.delete_person(d["zelda"].id)  # type: ignore[attr-defined]
    assert counts == {"faces": 4, "folders": 2, "examples": 3}
    blob = raw(store)
    assert b"Zelda Quokka" not in blob and d["crop_z"] not in blob  # type: ignore[operator]
    for v in d["vz"]:  # type: ignore[attr-defined]
        assert v not in blob
    # Quentin is untouched; Zelda's photos are analysed again later (faces come back unnamed).
    assert b"Quentin Xylo" in blob and store.person_by_name("Quentin Xylo") is not None
    assert "z0" not in store.analysed("/a") and "q0" in store.analysed("/a")


def test_clear_folder_keeps_persons_and_examples(filled: tuple[PeopleStore, dict[str, object]]) -> None:
    store, d = filled
    assert store.clear_folder("/a") == 6
    assert store.faces("/a") == [] and store.analysed("/a") == {}
    assert len(store.faces("/b")) == 1
    assert len(store.examples()[d["quentin"].id]) == 3  # type: ignore[attr-defined]
    assert d["crop_q"] not in raw(store)  # type: ignore[operator]


def test_clear_all_leaves_an_empty_database(filled: tuple[PeopleStore, dict[str, object]]) -> None:
    store, d = filled
    store.set_setting("faces.consent", "given")
    counts = store.clear_all()
    assert counts == {"persons": 2, "faces": 7}
    blob = raw(store)
    for needle in (b"Zelda Quokka", b"Quentin Xylo", d["crop_z"], d["crop_q"], *d["vz"], *d["vq"]):  # type: ignore[misc]
        assert needle not in blob
    assert store.persons() == [] and store.examples() == {} and store.faces("/a") == []
    assert store.consent == "given"  # settings hold no personal data and are kept


def test_no_face_data_in_the_culling_catalog(tmp_path: Path, filled: tuple[PeopleStore, dict[str, object]]) -> None:
    store, d = filled
    folder = tmp_path / "photos"
    touch_files(folder, ["a.jpg"])
    catalog = SessionStore(tmp_path / "sessions.sqlite3")
    catalog.open(folder)
    catalog.close()
    blob = (tmp_path / "sessions.sqlite3").read_bytes()
    assert b"Zelda" not in blob and d["vz"][0] not in blob  # type: ignore[index]


def test_history_forgets_edits_of_deleted_data(tmp_path: Path) -> None:
    folder = tmp_path / "photos"
    touch_files(folder, ["a.jpg"])
    catalog = SessionStore(tmp_path / "s.sqlite3")
    h = DecisionHistory(catalog, catalog.open(folder))
    f = Face(7, "/f", "a", "s", (0, 0, .1, .1), (0.,) * 10, .9, to_bytes(person(1)))
    named = Face(7, "/f", "a", "s", (0, 0, .1, .1), (0.,) * 10, .9, f.vector, None, FaceState.NAMED, "zelda")
    h.apply_people(PeopleChange((f,), (named,), "Name person"))
    assert h.can_undo
    h.drop_people(set(), {"zelda"})
    assert not h.can_undo
    catalog.close()
