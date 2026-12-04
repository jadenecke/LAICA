"""Clusters, examples, edits, filters and suggestions (feature 005: T015, T016, T024, T036;
contracts/recognition-rules.md), with synthetic face vectors."""

from __future__ import annotations

from dataclasses import replace

from laica.core import faces as fz
from laica.core.models import ExampleFace, Face, FaceState, Person
from tests.helpers.face_vectors import faces, look_alike, person, to_bytes

_ids = iter(range(1, 100000))


def mk(item: str, v, state: FaceState = FaceState.UNNAMED, pid: str | None = None) -> Face:  # noqa: ANN001
    return Face(next(_ids), "/f", item, "s", (0.1, 0.1, 0.2, 0.2), (0.0,) * 10, 0.9, to_bytes(v), None, state, pid)


def shoot(n_persons: int = 3, per: int = 6) -> tuple[list[Face], list[list[Face]]]:
    """Faces of ``n_persons`` people spread over photos p0…; returns all faces and per person."""
    all_faces: list[Face] = []
    by_person: list[list[Face]] = []
    for p in range(n_persons):
        mine = [mk(f"p{(p * per + i):03d}", v) for i, v in enumerate(faces(person(10 + p), per, seed=p))]
        by_person.append(mine)
        all_faces.extend(mine)
    return all_faces, by_person


# -- clusters (T015) ----------------------------------------------------------------------------


def test_three_persons_three_clusters() -> None:
    all_faces, by_person = shoot()
    got = fz.clusters(all_faces)
    assert sorted(sorted(f.id for f in c) for c in got) == sorted(sorted(f.id for f in p) for p in by_person)


def test_an_unclear_face_does_not_join_two_people() -> None:
    """A blurred or profile face that resembles two people equally must not link their clusters."""
    import numpy as np

    a, b = person(1), person(2)
    fa = [mk(f"a{i}", v) for i, v in enumerate(faces(a, 6))]
    fb = [mk(f"b{i}", v) for i, v in enumerate(faces(b, 6, seed=4))]
    mid = a + b
    bridge = mk("x", mid / np.linalg.norm(mid))
    got = fz.clusters([*fa, bridge, *fb])
    assert not any({"a", "b"} <= {f.item[0] for f in c} for c in got)
    assert sorted(len(c) for c in got if len(c) > 1)[-2:] in ([6, 7], [6, 6])


def test_singles_last_and_order_by_first_appearance() -> None:
    all_faces, _ = shoot(2, 4)
    lone = mk("z999", person(99))
    got = fz.clusters([lone, *reversed(all_faces)], order={f.item: i for i, f in enumerate(all_faces)})
    assert [c[0].item for c in got[:2]] == ["p000", "p004"] and got[-1] == [lone]
    assert fz.clusters(all_faces) == fz.clusters(list(all_faces))  # deterministic


def test_only_unnamed_faces_are_clustered() -> None:
    all_faces, by_person = shoot(2, 4)
    named = [replace(f, state=FaceState.NAMED, person_id="anna") for f in by_person[0]]
    got = fz.clusters(named + by_person[1])
    assert len(got) == 1 and {f.id for f in got[0]} == {f.id for f in by_person[1]}


# -- examples -------------------------------------------------------------------------------------


def test_examples_are_varied_and_capped() -> None:
    vs = faces(person(5), 40, spread=0.7)
    picked = fz.choose_examples([to_bytes(v) for v in vs], k=fz.EXAMPLES_MAX)
    assert len(picked) == fz.EXAMPLES_MAX and len(set(picked)) == fz.EXAMPLES_MAX
    assert sorted(fz.choose_examples([to_bytes(v) for v in vs[:3]])) == [0, 1, 2]


# -- edits (T016) ---------------------------------------------------------------------------------


def test_name_merge_move_ignore() -> None:
    all_faces, by_person = shoot(2, 3)
    anna = Person("anna", "Anna")
    ch = fz.name_faces(by_person[0], anna, new=True)
    assert all(f.state is FaceState.NAMED and f.person_id == "anna" for f in ch.faces_after)
    assert ch.persons_after == (anna,) and ch.persons_before == () and ch.label == "Name person"
    named = list(ch.faces_after)
    ben = Person("ben", "Ben")
    merged = fz.merge_persons(anna, ben, [replace(f, state=FaceState.NAMED, person_id="ben") for f in by_person[1]])
    assert all(f.person_id == "anna" for f in merged.faces_after) and merged.persons_before == (ben,)
    moved = fz.move_faces(named[:1], None)
    assert moved.faces_after[0].state is FaceState.UNNAMED and moved.faces_after[0].person_id is None
    ign = fz.ignore_faces(by_person[1][:2], True)
    assert all(f.state is FaceState.IGNORED and f.person_id is None for f in ign.faces_after)
    back = fz.ignore_faces(list(ign.faces_after), False)
    assert all(f.state is FaceState.UNNAMED for f in back.faces_after)
    ren = fz.rename_person(anna, "Anna M.")
    assert ren.persons_after[0].name == "Anna M." and ren.persons_before == (anna,)


# -- filter (T024) ----------------------------------------------------------------------------


def test_person_filter_all_and_any() -> None:
    a, b = person(1), person(2)
    fa, fb = faces(a, 2), faces(b, 2, seed=3)
    items = [
        mk("i1", fa[0], FaceState.NAMED, "anna"),
        mk("i2", fa[1], FaceState.SUGGESTED, "anna"), mk("i2", fb[0], FaceState.CONFIRMED, "ben"),
        mk("i3", fb[1], FaceState.IGNORED),
    ]
    persons, suggested_only = fz.photo_persons(items)
    assert persons == {"i1": {"anna"}, "i2": {"anna", "ben"}}
    assert suggested_only == {"i2": {"anna"}}
    both = fz.PersonFilter(frozenset({"anna", "ben"}), fz.FilterMode.ALL)
    either = fz.PersonFilter(frozenset({"anna", "ben"}), fz.FilterMode.ANY)
    assert [i for i in ("i1", "i2", "i3") if both.matches(persons.get(i, set()))] == ["i2"]
    assert [i for i in ("i1", "i2", "i3") if either.matches(persons.get(i, set()))] == ["i1", "i2"]


def test_unnamed_clusters_are_searchable() -> None:
    all_faces, by_person = shoot(2, 3)
    cl = fz.clusters(all_faces)
    persons, _ = fz.photo_persons(all_faces, fz.cluster_keys(cl))
    key = fz.cluster_key(1)
    assert {i for i, ids in persons.items() if key in ids} == {f.item for f in cl[0]}


# -- suggestions (T036) --------------------------------------------------------------------------


def _examples(pid: str, centre, n: int = 6, seed: int = 0) -> list[ExampleFace]:  # noqa: ANN001
    return [ExampleFace(pid, to_bytes(v)) for v in faces(centre, n, seed=seed)]


def test_known_persons_are_suggested_strangers_not() -> None:
    a, b, stranger = person(1), person(2), person(3)
    ex = {"anna": _examples("anna", a), "ben": _examples("ben", b, seed=1)}
    new = [mk("n1", faces(a, 1, seed=50)[0]), mk("n2", faces(b, 1, seed=51)[0]), mk("n3", stranger)]
    got = {f.item: f for f in fz.suggest(new, ex, set())}
    assert got["n1"].state is FaceState.SUGGESTED and got["n1"].person_id == "anna"
    assert got["n2"].person_id == "ben" and got["n1"].similarity is not None
    assert "n3" not in got  # unchanged: stays unnamed


def test_look_alikes_and_rejections_stay_unnamed() -> None:
    import numpy as np

    a = person(1)
    twin = look_alike(a, 0.85)
    ex = {"anna": _examples("anna", a), "tina": _examples("tina", twin, seed=2)}
    mid = a + twin
    between = mk("x", mid / np.linalg.norm(mid))  # halfway between the two look-alikes
    got = fz.suggest([between], ex, set())
    assert all(f.state is not FaceState.SUGGESTED for f in got) or not got
    f = mk("y", faces(a, 1, seed=60)[0])
    only_anna = {"anna": ex["anna"]}
    assert fz.suggest([f], only_anna, set())[0].person_id == "anna"
    assert fz.suggest([f], only_anna, {(f.id, "anna")}) == []  # "not Anna" is remembered


def test_user_decisions_are_never_changed() -> None:
    a = person(1)
    ex = {"anna": _examples("anna", a)}
    v = faces(a, 1, seed=70)[0]
    for state, pid in ((FaceState.NAMED, "ben"), (FaceState.CONFIRMED, "ben"), (FaceState.IGNORED, None)):
        assert fz.suggest([mk("z", v, state, pid)], ex, set()) == []
    # A suggestion that no longer holds (the person's examples changed) is withdrawn.
    old = mk("w", person(9), FaceState.SUGGESTED, "anna")
    (back,) = fz.suggest([old], ex, set())
    assert back.state is FaceState.UNNAMED and back.person_id is None


def test_confirm_and_reject() -> None:
    a = person(1)
    s1 = mk("c", faces(a, 1)[0], FaceState.SUGGESTED, "anna")
    ch = fz.confirm_faces([s1])
    assert ch.faces_after[0].state is FaceState.CONFIRMED and ch.label == "Confirm"
    rj = fz.reject_faces([s1])
    assert rj.faces_after[0].state is FaceState.UNNAMED and rj.rejections_added == ((s1.id, "anna"),)


def test_empty_and_single() -> None:
    assert fz.clusters([]) == []
    lone = mk("a", person(1))
    assert fz.clusters([lone]) == [[lone]]
    assert fz.suggest([], {}, set()) == []


# -- clusters join the library under placeholder names (rule 2a) ---------------------------------


def test_placeholder_names_continue_after_the_highest() -> None:
    assert fz.is_auto_name("Unnamed person 7") and not fz.is_auto_name("Unnamed person Anna")
    assert not fz.is_auto_name("Anna")
    assert fz.next_auto_names(["Anna", "Unnamed person 2", "Unnamed person 9"], 2) == [
        "Unnamed person 10", "Unnamed person 11"]
    assert fz.next_auto_names([], 1) == ["Unnamed person 1"]


def test_clusters_are_adopted_singles_are_not() -> None:
    all_faces, _ = shoot(2, 4)
    single = mk("z999", faces(person(99), 1, seed=5)[0])
    groups = fz.clusters([*all_faces, single])
    ids = iter(["a", "b", "c"])
    persons, changed = fz.adopt_clusters(groups, ["Unnamed person 1"], lambda: next(ids))
    assert [p.name for p in persons] == ["Unnamed person 2", "Unnamed person 3"]
    assert len(changed) == 8 and single.id not in {f.id for f in changed}
    assert {f.state for f in changed} == {FaceState.NAMED}
    assert {f.person_id for f in changed} == {"a", "b"}


def test_ignoring_can_drop_a_placeholder_person() -> None:
    p = Person("x", "Unnamed person 4")
    f = mk("p1", faces(person(1), 1)[0], FaceState.NAMED, "x")
    change = fz.ignore_faces([f], True, drop=p)
    assert change.persons_before == (p,) and change.persons_after == ()
    assert change.faces_after[0].state is FaceState.IGNORED


# -- all examples stored, EXAMPLES_MAX used (calibration, T050) ------------------------------------


def test_all_examples_are_stored_but_only_examples_max_recognise() -> None:
    vs = faces(person(6), 45, spread=0.7)
    pool = [ExampleFace("p", to_bytes(v), 2026, f"f:{i}") for i, v in enumerate(vs)]
    assert fz.EXAMPLES_STORE_ALL  # TEMPORARY: switched off before the release
    assert fz.stored_examples(pool) == pool
    used = fz.matching_examples(pool)
    assert len(used) == fz.EXAMPLES_MAX and all(e in pool for e in used)
    assert len(fz.matching_examples(pool, k=40)) == 40


# -- look-alike order (the "Sort people" board) ---------------------------------------------------


def test_lookalike_order_puts_alike_people_side_by_side() -> None:
    a, b, c = person(10), person(11), person(12)
    twin_a = look_alike(a, 0.9)  # alike to a
    centres = [fz.centroid([to_bytes(v) for v in faces(x, 3, seed=i)]) for i, x in enumerate((a, b, twin_a, c))]
    order = fz.lookalike_order(centres, [5, 9, 1, 2])
    assert order[0] == 1  # the largest first
    assert sorted(order) == [0, 1, 2, 3]
    assert abs(order.index(0) - order.index(2)) == 1  # a and its look-alike next to each other
    assert fz.lookalike_order([], []) == []


def test_faces_of_one_photo_are_never_one_group() -> None:
    """Calibration 2026-12-03: one person is not twice in one photo, so two alike faces of the
    same photo (twins, a mirror, siblings) stay apart while the others still join them."""
    a = person(20)
    vs = faces(a, 4, seed=3)
    same_photo = [mk("IMG1", vs[0]), mk("IMG1", vs[1])]
    rest = [mk("IMG2", vs[2]), mk("IMG3", vs[3])]
    groups = fz.clusters(same_photo + rest)
    together = [g for g in groups if len(g) > 1]
    assert all(len({f.item for f in g}) == len(g) for g in groups)
    assert together and max(len(g) for g in together) == 3


def test_clustering_a_thousand_faces_is_fast() -> None:
    import time

    all_faces, _ = shoot(40, 30)
    t = time.perf_counter()
    groups = fz.clusters(all_faces)
    assert time.perf_counter() - t < 2.0
    assert len([g for g in groups if len(g) > 1]) >= 40


# -- separating persons merged by mistake (People window) -----------------------------------------


def test_by_similarity_puts_the_odd_faces_last() -> None:
    a, b = faces(person(30), 6, seed=1), faces(person(31), 2, seed=2)
    vectors = [to_bytes(v) for v in (a[0], b[0], *a[1:4], b[1], *a[4:])]
    order = [i for i, _s in fz.by_similarity(vectors)]
    assert set(order[-2:]) == {1, 5}
    assert fz.by_similarity([]) == []


def test_split_examples_follow_the_moved_faces() -> None:
    a, b = faces(person(32), 5, seed=3), faces(person(33), 3, seed=4)
    moved = [to_bytes(v) for v in b[:2]]
    remaining = [to_bytes(v) for v in a]
    orphan_b = ExampleFace("p", to_bytes(b[2]))  # an example whose face is gone (folder cleared)
    orphan_a = ExampleFace("p", to_bytes(faces(person(32), 1, seed=9)[0]))
    examples = [ExampleFace("p", moved[0]), ExampleFace("p", remaining[0]), orphan_b, orphan_a]
    keep, move = fz.split_examples(examples, moved, remaining)
    assert {e.vector for e in move} == {moved[0], orphan_b.vector}
    assert {e.vector for e in keep} == {remaining[0], orphan_a.vector}


def test_person_filter_combines_persons_and_objects() -> None:
    """Feature 007 (T035): object tokens ("obj:dog") combine with person ids unchanged."""
    from laica.core.faces import FilterMode, PersonFilter

    dog_and_anna = PersonFilter(frozenset({"obj:dog", "p1"}), FilterMode.ALL)
    assert dog_and_anna.matches({"p1", "obj:dog", "obj:person"})
    assert not dog_and_anna.matches({"obj:dog"})
    either = PersonFilter(frozenset({"obj:dog", "p1"}), FilterMode.ANY)
    assert either.matches({"obj:dog"}) and either.matches({"p1"}) and not either.matches({"obj:cat"})
    assert PersonFilter(frozenset({"obj:dog"})).with_person("obj:cat", FilterMode.ANY).matches({"obj:cat"})
