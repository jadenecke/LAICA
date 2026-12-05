"""Faces and persons: clusters, examples, suggestions, edits, the person filter (feature 005,
contracts/recognition-rules.md, data-model.md).

Pure Python with NumPy; no Qt, no models (the 128-number face descriptions come from
``laica.imaging.face_models``). Recognition only ever *suggests* (Principle II): faces the user
named, confirmed or ignored are never changed here.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum

import numpy as np
from numpy.typing import NDArray

from laica.core.models import ExampleFace, Face, FaceState, PeopleChange, Person

FACES_VERSION = 1

# contracts/recognition-rules.md (version 1); provisional until calibrated (tasks T050)
CLUSTER_SIM = 0.30  # calibrated 2026-12-03 on a private sample set (was 0.45: people split up)
CLUSTER_MEAN = 0.30
MATCH_SIM = 0.50
MATCH_MARGIN = 0.08


def _examples_max() -> int:
    """Example faces used for recognition per person; ``LAICA_FACE_EXAMPLES=n`` overrides it for
    calibration (tasks T050: compare 20 with 50)."""
    try:
        return max(1, int(os.environ.get("LAICA_FACE_EXAMPLES", "20")))
    except ValueError:
        return 20


EXAMPLES_MAX = _examples_max()
# TEMPORARY for calibration (T050): every named / confirmed face is stored as an example, and
# recognition uses only EXAMPLES_MAX of them (``matching_examples``). Set to False before the
# release: then only EXAMPLES_MAX are stored, as data-model.md ExampleFace describes.
EXAMPLES_STORE_ALL = True  # TEMPORARY until the app's finalization (kept on purpose, feature 008 FR-010)

Vec = NDArray[np.float32]


def as_vec(data: bytes) -> Vec:
    v = np.frombuffer(data, dtype="<f4").astype(np.float32)
    n = float(np.linalg.norm(v))
    return v / n if n > 0 else v


def _matrix(faces: Sequence[Face]) -> Vec:
    if not faces:
        return np.zeros((0, 128), dtype=np.float32)
    return np.stack([as_vec(f.vector) for f in faces])


# --------------------------------------------------------------------------------------------
# Clusters of unnamed faces (rule 2)
# --------------------------------------------------------------------------------------------


def _components(sims: Vec, threshold: float) -> list[list[int]]:
    n = sims.shape[0]
    parent = list(range(n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    rows, cols = np.nonzero(np.triu(sims >= threshold, k=1))
    for i, j in zip(rows.tolist(), cols.tolist(), strict=True):
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[max(ri, rj)] = min(ri, rj)
    groups: dict[int, list[int]] = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    return list(groups.values())


def _average_link(idx: list[int], sims: Vec, apart: NDArray[np.bool_]) -> list[list[int]]:
    """Average-linkage clustering of one component: two groups merge only while their faces are
    alike on average (≥ CLUSTER_SIM) — one unclear face resembling two people cannot join them —
    and never when they share a photo (``apart``: one person is not twice in one photo).

    Each group keeps its best partner, so a merge only re-checks the rows it touched (fast for
    a component of a thousand faces). ``total[a, b]`` is the sum of similarities of groups a, b.
    """
    k = len(idx)
    if k == 1:
        return [idx]
    total = sims[np.ix_(idx, idx)].astype(np.float64)
    size = np.ones(k)
    alive = np.ones(k, dtype=bool)
    blocked = apart[np.ix_(idx, idx)].copy()
    np.fill_diagonal(blocked, True)
    avg = np.where(blocked, -np.inf, total)
    best_j = avg.argmax(axis=1)
    best = avg[np.arange(k), best_j]
    members: list[list[int]] = [[i] for i in idx]
    while True:
        a = int(np.argmax(best))
        if best[a] < CLUSTER_SIM:
            break
        a, b = sorted((a, int(best_j[a])))
        total[a, :] += total[b, :]
        total[:, a] = total[a, :]
        size[a] += size[b]
        alive[b] = False
        blocked[a, :] |= blocked[b, :]
        blocked[:, a] = blocked[a, :]
        members[a] = members[a] + members[b]
        row = total[a, :] / (size[a] * size)
        row[blocked[a, :] | ~alive] = -np.inf
        avg[a, :] = row
        avg[:, a] = row
        avg[b, :] = -np.inf
        avg[:, b] = -np.inf
        best[b] = -np.inf
        stale = np.nonzero(alive & ((best_j == a) | (best_j == b)))[0].tolist()
        for i in {*stale, a}:
            best_j[i] = int(np.argmax(avg[i]))
            best[i] = avg[i, best_j[i]]
        better = alive & (avg[:, a] > best)
        better[a] = False
        best_j[better] = a
        best[better] = avg[better, a]
    return [members[i] for i in range(k) if alive[i]]


def _split(idx: list[int], sims: Vec, apart: NDArray[np.bool_]) -> list[list[int]]:
    """Split a single-link component into average-link groups whose members are alike on
    average (≥ CLUSTER_MEAN within a group)."""
    out: list[list[int]] = []
    for g in _average_link(idx, sims, apart):
        if len(g) >= 3:
            sub = sims[np.ix_(g, g)]
            mean = (float(sub.sum()) - len(g)) / (len(g) * (len(g) - 1))
            if mean < CLUSTER_MEAN:
                out.extend([i] for i in g)
                continue
        out.append(g)
    return out


def clusters(faces: Sequence[Face], order: Mapping[str, int] | None = None) -> list[list[Face]]:
    """Groups of UNNAMED faces that look alike; groups ordered by first appearance (gallery
    ``order`` of items, then face id), one-face groups last. Deterministic."""
    unnamed = sorted((f for f in faces if f.state is FaceState.UNNAMED),
                     key=lambda f: ((order or {}).get(f.item, 1 << 30), f.item, f.id))
    if not unnamed:
        return []
    m = _matrix(unnamed)
    sims = m @ m.T
    photo = np.array([f.item for f in unnamed])
    apart = photo[:, None] == photo[None, :]  # faces of one photo are different people
    groups: list[list[int]] = []
    for comp in _components(sims, CLUSTER_SIM):
        groups.extend(_split(sorted(comp), sims, apart))
    groups.sort(key=lambda g: (len(g) == 1, min(g)))
    return [[unnamed[i] for i in sorted(g)] for g in groups]


def cluster_key(n: int) -> str:
    """Filter / list id of "Unnamed person n" (1-based, in the order of ``clusters``)."""
    return f"cluster:{n}"


def cluster_keys(groups: Sequence[Sequence[Face]]) -> dict[int, str]:
    """Face id → cluster key, for clusters of two or more faces."""
    return {f.id: cluster_key(i) for i, g in enumerate(groups, start=1) if len(g) > 1 for f in g}


# Clusters are added to the person library under a placeholder name (rule 2a).
AUTO_PREFIX = "Unnamed person"
_AUTO = re.compile(rf"^{AUTO_PREFIX} (\d+)$")


def is_auto_name(name: str) -> bool:
    """A placeholder name LAICA gave (``Unnamed person 7``); the user has not named the person."""
    return _AUTO.match(name) is not None


def next_auto_names(existing: Iterable[str], n: int) -> list[str]:
    """``n`` new placeholder names, numbered after the highest one in the library."""
    top = max((int(m.group(1)) for name in existing if (m := _AUTO.match(name))), default=0)
    return [f"{AUTO_PREFIX} {top + i}" for i in range(1, n + 1)]


def adopt_clusters(groups: Sequence[Sequence[Face]], existing_names: Iterable[str],
                   new_id: Callable[[], str]) -> tuple[list[Person], list[Face]]:
    """Every cluster of two or more faces becomes a library person with a placeholder name; its
    faces are NAMED to it. Returns the new persons and the changed faces."""
    multi = [g for g in groups if len(g) > 1]
    names = next_auto_names(existing_names, len(multi))
    persons: list[Person] = []
    changed: list[Face] = []
    for group, name in zip(multi, names, strict=True):
        person = Person(new_id(), name)
        persons.append(person)
        changed.extend(replace(f, state=FaceState.NAMED, person_id=person.id, similarity=None) for f in group)
    return persons, changed


# --------------------------------------------------------------------------------------------
# Example faces of a person (rule 4, research F6)
# --------------------------------------------------------------------------------------------


def choose_examples(vectors: Sequence[bytes], k: int = EXAMPLES_MAX) -> list[int]:
    """Indices of up to ``k`` varied faces: the most typical first, then farthest-point."""
    if len(vectors) <= k:
        return list(range(len(vectors)))
    m = np.stack([as_vec(v) for v in vectors])
    centre = m.mean(axis=0)
    first = int(np.argmax(m @ centre))
    chosen = [first]
    best = m @ m[first]  # similarity to the nearest chosen example
    while len(chosen) < k:
        nxt = int(np.argmin(np.where(np.isin(np.arange(len(m)), chosen), np.inf, best)))
        chosen.append(nxt)
        best = np.maximum(best, m @ m[nxt])
    return chosen


def stored_examples(examples: Sequence[ExampleFace]) -> list[ExampleFace]:
    """The examples kept in the library: all of them while ``EXAMPLES_STORE_ALL`` is on, else
    the ``EXAMPLES_MAX`` chosen for recognition."""
    if EXAMPLES_STORE_ALL:
        return list(examples)
    return matching_examples(examples)


def matching_examples(examples: Sequence[ExampleFace], k: int | None = None) -> list[ExampleFace]:
    """The examples recognition compares with: up to ``k`` (EXAMPLES_MAX) varied ones."""
    chosen = choose_examples([e.vector for e in examples], k or EXAMPLES_MAX)
    return [examples[i] for i in chosen]


def split_examples(examples: Sequence[ExampleFace], moved: Sequence[bytes], remaining: Sequence[bytes],
                   margin: float = 0.05) -> tuple[list[ExampleFace], list[ExampleFace]]:
    """Faces moved to another person take their examples along: an example taken from a moved face
    goes with it; an example whose face no longer exists (folder cleared) goes when it is clearly
    more like the moved faces than the remaining ones. Returns (kept, moved examples)."""
    moved_set = set(moved)
    face_set = moved_set | set(remaining)
    mc = centroid(moved) if moved else None
    rc = centroid(remaining) if remaining else None
    keep: list[ExampleFace] = []
    move: list[ExampleFace] = []
    for e in examples:
        if e.vector in moved_set:
            move.append(e)
        elif e.vector in face_set or mc is None:
            keep.append(e)
        else:
            v = as_vec(e.vector)
            to_moved = float(v @ mc)
            to_rest = float(v @ rc) if rc is not None else -1.0
            (move if to_moved > to_rest + margin else keep).append(e)
    return keep, move


def by_similarity(vectors: Sequence[bytes]) -> list[tuple[int, float]]:
    """Indices from most to least like the group's typical face, with the similarity: faces of a
    wrongly merged second person end up together at the end."""
    if not vectors:
        return []
    c = centroid(vectors)
    sims = [(i, float(as_vec(v) @ c)) for i, v in enumerate(vectors)]
    return sorted(sims, key=lambda t: (-t[1], t[0]))


# --------------------------------------------------------------------------------------------
# Look-alike order (the "Sort people" board)
# --------------------------------------------------------------------------------------------


def centroid(vectors: Sequence[bytes]) -> Vec:
    """The normalised mean of face vectors (a group's or person's typical face)."""
    m = np.stack([as_vec(v) for v in vectors]).mean(axis=0)
    n = float(np.linalg.norm(m))
    return (m / n if n > 0 else m).astype(np.float32)


def lookalike_order(centres: Sequence[Vec], sizes: Sequence[int]) -> list[int]:
    """An order that puts alike people next to each other: start with the largest, then always
    the most alike of the rest to the one placed last (greedy chain). Deterministic."""
    n = len(centres)
    if n == 0:
        return []
    m = np.stack(centres)
    sims = m @ m.T
    left = set(range(n))
    cur = min(range(n), key=lambda i: (-sizes[i], i))
    out = [cur]
    left.discard(cur)
    while left:
        cur = max(left, key=lambda j: (float(sims[cur, j]), -j))
        out.append(cur)
        left.discard(cur)
    return out


# --------------------------------------------------------------------------------------------
# Suggestions (rule 3)
# --------------------------------------------------------------------------------------------


def suggest(faces: Sequence[Face], examples: Mapping[str, Sequence[ExampleFace]],
            rejections: set[tuple[int, str]]) -> list[Face]:
    """Faces whose suggestion changes: UNNAMED → SUGGESTED for a confident match, SUGGESTED →
    another person or back to UNNAMED. NAMED, CONFIRMED and IGNORED faces are never touched."""
    candidates = [f for f in faces if f.state in (FaceState.UNNAMED, FaceState.SUGGESTED)]
    persons = [(pid, np.stack([as_vec(e.vector) for e in ex])) for pid, ex in examples.items() if ex]
    if not candidates:
        return []
    changed: list[Face] = []
    for f in candidates:
        v = as_vec(f.vector)
        scores = sorted(((float(np.max(m @ v)), pid) for pid, m in persons
                         if (f.id, pid) not in rejections), reverse=True)
        best, pid = scores[0] if scores else (0.0, "")
        second = scores[1][0] if len(scores) > 1 else -1.0
        if scores and best >= MATCH_SIM and best - second >= MATCH_MARGIN:
            new = replace(f, state=FaceState.SUGGESTED, person_id=pid, similarity=round(best, 4))
        else:
            new = replace(f, state=FaceState.UNNAMED, person_id=None, similarity=None)
        if (new.state, new.person_id) != (f.state, f.person_id):
            changed.append(new)
    return changed


# --------------------------------------------------------------------------------------------
# Edits (data-model.md FolderFace.state transitions); each one PeopleChange
# --------------------------------------------------------------------------------------------


def name_faces(faces: Iterable[Face], person: Person, new: bool) -> PeopleChange:
    before = tuple(faces)
    after = tuple(replace(f, state=FaceState.NAMED, person_id=person.id, similarity=None) for f in before)
    return PeopleChange(before, after, "Name person", (), (person,) if new else ())


def merge_persons(keep: Person, other: Person, faces_of_other: Iterable[Face]) -> PeopleChange:
    before = tuple(faces_of_other)
    after = tuple(replace(f, person_id=keep.id) for f in before)
    return PeopleChange(before, after, "Merge persons", (other,), ())


def move_faces(faces: Iterable[Face], person: Person | None) -> PeopleChange:
    before = tuple(faces)
    if person is None:
        after = tuple(replace(f, state=FaceState.UNNAMED, person_id=None, similarity=None) for f in before)
    else:
        after = tuple(replace(f, state=FaceState.NAMED, person_id=person.id, similarity=None) for f in before)
    return PeopleChange(before, after, "Move face")


def ignore_faces(faces: Iterable[Face], on: bool, drop: Person | None = None) -> PeopleChange:
    """Ignore (or stop ignoring) faces; ``drop`` is a placeholder-named person left without faces,
    removed from the library in the same (undoable) step."""
    before = tuple(faces)
    state = FaceState.IGNORED if on else FaceState.UNNAMED
    after = tuple(replace(f, state=state, person_id=None, similarity=None) for f in before)
    return PeopleChange(before, after, "Ignore face" if on else "Stop ignoring face",
                        (drop,) if drop is not None else (), ())


def confirm_faces(faces: Iterable[Face]) -> PeopleChange:
    before = tuple(f for f in faces if f.state is FaceState.SUGGESTED)
    after = tuple(replace(f, state=FaceState.CONFIRMED) for f in before)
    return PeopleChange(before, after, "Confirm")


def reject_faces(faces: Iterable[Face]) -> PeopleChange:
    before = tuple(f for f in faces if f.state is FaceState.SUGGESTED and f.person_id)
    after = tuple(replace(f, state=FaceState.UNNAMED, person_id=None, similarity=None) for f in before)
    return PeopleChange(before, after, "Reject suggestion",
                        rejections_added=tuple((f.id, str(f.person_id)) for f in before))


def rename_person(person: Person, name: str) -> PeopleChange:
    return PeopleChange((), (), "Rename person", (person,), (Person(person.id, name),))


# --------------------------------------------------------------------------------------------
# Who is in which photo; the person filter (research F9)
# --------------------------------------------------------------------------------------------


def photo_persons(faces: Iterable[Face], clusters_of: Mapping[int, str] | None = None
                  ) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    """``item → person ids`` (and cluster keys of unnamed faces), and ``item → ids`` that rest only
    on a suggestion. Ignored faces never count."""
    persons: dict[str, set[str]] = {}
    firm: dict[str, set[str]] = {}
    for f in faces:
        if f.state is FaceState.IGNORED:
            continue
        key = f.person_id if f.person_id else (clusters_of or {}).get(f.id)
        if key is None:
            continue
        persons.setdefault(f.item, set()).add(key)
        if f.state is not FaceState.SUGGESTED:
            firm.setdefault(f.item, set()).add(key)
    suggested_only = {item: ids - firm.get(item, set()) for item, ids in persons.items()
                      if ids - firm.get(item, set())}
    return persons, suggested_only


class FilterMode(StrEnum):
    ALL = "ALL"  # together: every chosen person is in the photo
    ANY = "ANY"  # either: at least one of them


@dataclass(frozen=True)
class PersonFilter:
    ids: frozenset[str]
    mode: FilterMode = FilterMode.ALL

    def matches(self, present: set[str] | frozenset[str]) -> bool:
        if not self.ids:
            return True
        if self.mode is FilterMode.ALL:
            return self.ids <= present
        return bool(self.ids & present)

    def with_person(self, pid: str, mode: FilterMode | None = None) -> PersonFilter:
        return PersonFilter(self.ids | {pid}, mode or self.mode)
