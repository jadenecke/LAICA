"""The people database (feature 005, T006; data-model.md, research F7)."""

from __future__ import annotations

from pathlib import Path

import pytest

from laica.core.models import ExampleFace, Face, FaceState, Person
from laica.core.people_store import PeopleStore
from laica.platform import paths
from tests.helpers.face_vectors import faces, person, to_bytes


def face(folder: str, item: str, v: bytes, state: FaceState = FaceState.UNNAMED, pid: str | None = None,
         sig: str = "s1") -> Face:
    return Face(0, folder, item, sig, (0.1, 0.1, 0.2, 0.3), (0.1,) * 10, 0.95, v, b"jpg", state, pid)


@pytest.fixture
def store(tmp_path: Path) -> PeopleStore:
    s = PeopleStore(tmp_path / "people.sqlite3")
    yield s
    s.close()


def test_settings_defaults_and_values(store: PeopleStore) -> None:
    assert store.enabled is True and store.consent == "unknown"
    store.set_setting("faces.consent", "given")
    store.set_setting("faces.enabled", "false")
    assert store.consent == "given" and store.enabled is False
    with pytest.raises(ValueError):
        store.set_setting("faces.consent", "maybe")
    with pytest.raises(KeyError):
        store.set_setting("faces.other", "x")


def test_persons_unique_by_name(store: PeopleStore) -> None:
    anna = store.new_person("  Anna   Maier ")
    assert anna.name == "Anna Maier"
    store.save_persons([anna])
    assert store.person_by_name("anna maier") == anna
    import sqlite3

    with pytest.raises(sqlite3.IntegrityError):
        store.save_persons([store.new_person("ANNA MAIER")])
    with pytest.raises(ValueError):
        Person("x", "   ")
    with pytest.raises(ValueError):
        Person("x", "a" * 121)


def test_faces_round_trip_and_states(store: PeopleStore) -> None:
    a = person(1)
    vs = [to_bytes(v) for v in faces(a, 3)]
    stored = store.add_analysis("/f", [("i1", "s1", [face("/f", "i1", vs[0]), face("/f", "i1", vs[1])]),
                                       ("i2", "s2", []), ("i3", "s3", [face("/f", "i3", vs[2], sig="s3")])], 1)
    assert [f.id for f in stored] == sorted(f.id for f in stored) and all(f.id > 0 for f in stored)
    assert store.analysed("/f") == {"i1": "s1", "i2": "s2", "i3": "s3"}  # i2: analysed, no face
    anna = store.new_person("Anna")
    store.save_persons([anna])
    from dataclasses import replace

    store.save_faces([replace(stored[0], state=FaceState.NAMED, person_id=anna.id)])
    got = store.faces("/f")
    assert got[0].state is FaceState.NAMED and got[0].person_id == anna.id and got[0].crop == b"jpg"
    assert got[0].vector == vs[0] and got[0].box == (0.1, 0.1, 0.2, 0.3)
    assert store.person_folders(anna.id) == [("/f", 1)]
    with pytest.raises(ValueError):
        face("/f", "i1", vs[0], FaceState.NAMED)  # a named face needs a person


def test_changed_files_invalidate_their_faces(store: PeopleStore) -> None:
    v = to_bytes(person(2))
    store.add_analysis("/f", [("i1", "s1", [face("/f", "i1", v)]), ("i2", "s2", [face("/f", "i2", v, sig="s2")])], 1)
    got = store.faces("/f", signatures={"i1": "s1", "i2": "CHANGED"})
    assert [f.item for f in got] == ["i1"] and set(store.analysed("/f")) == {"i1"}


def test_examples_and_rejections_cascade(store: PeopleStore) -> None:
    anna = store.new_person("Anna")
    store.save_persons([anna])
    store.set_examples(anna.id, [ExampleFace(anna.id, to_bytes(v), 2026, "/f:i1") for v in faces(person(3), 3)])
    assert len(store.examples()[anna.id]) == 3
    (f,) = store.add_analysis("/f", [("i1", "s1", [face("/f", "i1", to_bytes(person(4)))])], 1)
    store.add_rejections([(f.id, anna.id)])
    assert store.rejections() == {(f.id, anna.id)}
    store.save_persons([], removed_ids=[anna.id])
    assert store.examples() == {} and store.rejections() == set()


def test_database_lives_in_the_user_data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LAICA_DATA_DIR", str(tmp_path / "data"))
    p = paths.people_db_path()
    assert p == tmp_path / "data" / "people.sqlite3"
    s = PeopleStore(p)
    s.close()
    assert p.exists()


def test_removing_a_person_moves_or_releases_its_faces_elsewhere(store: PeopleStore) -> None:
    """A person merged away (or dropped) in one folder still has faces in other folders: they go
    to the kept person, or become unnamed again — never a named face without a person."""
    keep, gone, dropped = store.new_person("Anna"), store.new_person("Unnamed person 1"), store.new_person("B")
    store.save_persons([keep, gone, dropped])
    v = [to_bytes(x) for x in faces(person(1), 3)]
    store.add_analysis("/other", [("a", "s1", [face("/other", "a", v[0], FaceState.CONFIRMED, gone.id)]),
                                  ("b", "s1", [face("/other", "b", v[1], FaceState.SUGGESTED, dropped.id)]),
                                  ("c", "s1", [face("/other", "c", v[2], FaceState.IGNORED)])], 1)
    store.save_persons([], removed_ids=[gone.id, dropped.id], merged_into={gone.id: keep.id})
    by_item = {f.item: f for f in store.faces("/other")}
    assert (by_item["a"].state, by_item["a"].person_id) == (FaceState.CONFIRMED, keep.id)
    assert (by_item["b"].state, by_item["b"].person_id) == (FaceState.UNNAMED, None)
    assert [p.name for p in store.persons()] == ["Anna"]
