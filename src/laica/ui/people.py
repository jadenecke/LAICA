"""People in the open folder: analysis, clusters, suggestions, edits (feature 005).

The window owns one ``PeopleController``. It keeps the folder's faces in memory, schedules the
face analysis in the decode pool (after the descriptors, only with consent), recomputes clusters
and suggestions, applies edits through the shared undo history, and tells the gallery and the
sidebar who is in which photo. Writes go to ``people.sqlite3`` through the window's ordered
persist queue, never on the GUI thread.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Hashable, Sequence
from concurrent.futures import Future
from dataclasses import replace
from datetime import datetime
from typing import TYPE_CHECKING, Any

from laica.core import faces as fz
from laica.core.models import (
    ExampleFace,
    Face,
    FaceState,
    FolderSession,
    Item,
    PeopleChange,
    Person,
)
from laica.core.people_store import PeopleStore
from laica.imaging.decode_pool import face_batch_task
from laica.imaging.prefetch import Priority

if TYPE_CHECKING:
    from laica.ui.main_window import MainWindow

FACE_BATCH = 8
ASYNC_FACES = 500  # above this many faces, clusters and suggestions are computed off the GUI thread


class PeopleController:
    def __init__(self, window: MainWindow, store: PeopleStore) -> None:
        self.w = window
        self.store = store
        self.folder: str | None = None
        self.faces: dict[int, Face] = {}
        self.persons: dict[str, Person] = {}
        self.examples: dict[str, list[ExampleFace]] = {}
        self.rejections: set[tuple[int, str]] = set()
        self._matching: dict[str, tuple[list[ExampleFace], list[ExampleFace]]] = {}
        self.analysed: dict[str, str] = {}
        self.groups: list[list[Face]] = []
        self.cluster_of: dict[int, str] = {}
        self.item_persons: dict[str, set[str]] = {}
        self.suggested_only: dict[str, set[str]] = {}
        self._pending: set[str] = set()
        self._batches: dict[str, list[str]] = {}
        self._asked = False
        self._cleared: set[str] = set()  # folders whose face data the user cleared this session
        self._epoch = 0
        self.on_changed: Callable[[], None] = lambda: None  # the UI refreshes section / filter

    # -- loading (worker thread, then GUI) -------------------------------------------------

    def load(self, folder: str, items: Sequence[Item]) -> dict[str, Any]:
        """Runs in the folder-open worker thread: the folder's faces and the library."""
        signatures = {it.base_key: it.signature for it in items if not it.missing}
        return {
            "faces": self.store.faces(folder, signatures),
            "analysed": self.store.analysed(folder),
            "persons": self.store.persons(),
            "examples": self.store.examples(),
            "rejections": self.store.rejections(),
        }

    def folder_loaded(self, folder: str, data: dict[str, Any] | None) -> None:
        self.folder = folder
        data = data or {}
        self.faces = {f.id: f for f in data.get("faces", [])}
        self.analysed = dict(data.get("analysed", {}))
        self.persons = {p.id: p for p in data.get("persons", [])}
        self.examples = dict(data.get("examples", {}))
        self.rejections = set(data.get("rejections", set()))
        self._pending.clear()
        self._batches.clear()
        self.recompute(suggest=True)

    # -- analysis --------------------------------------------------------------------------

    @property
    def active(self) -> bool:
        return self.store.enabled and self.store.consent == "given"

    def start(self) -> None:
        """After the descriptors: analyse the photos not analysed yet (asks for consent once)."""
        if self.folder is None or self.w.session is None or not self.store.enabled or self.folder in self._cleared:
            return
        if self.store.consent == "unknown":
            if not self._asked:
                self._asked = True
                # Asked outside the result handler that called us (a modal dialog runs its own loop).
                from PySide6.QtCore import QTimer

                QTimer.singleShot(0, self._ask_then_start)
            return
        if self.store.consent != "given":
            return
        folder_path, gen = self.w.session.folder_path, self.w._generation  # noqa: SLF001
        todo = [it for it in self.w.model.items
                if not it.missing and self.analysed.get(it.base_key) != it.signature
                and it.base_key not in self._pending]
        for start in range(0, len(todo), FACE_BATCH):
            batch = todo[start:start + FACE_BATCH]
            keys = [it.base_key for it in batch]
            self._pending.update(keys)
            self._batches[keys[0]] = keys
            self.w.jobs.submit(("face", keys[0]), Priority.ANALYSIS,
                               lambda batch=batch: (gen, self.w.analysis_pool.run(face_batch_task, batch,
                                                                                 folder_path)))

    def _ask_then_start(self) -> None:
        if self.w._shut_down or self.store.consent != "unknown":  # noqa: SLF001
            return
        if self.w.ask_face_consent():
            self.start()

    @property
    def busy(self) -> bool:
        return bool(self._pending)

    def on_result(self, key: Hashable, result: Any) -> None:
        assert isinstance(key, tuple)
        keys = self._batches.pop(str(key[1]), [str(key[1])])
        folder = self.folder
        if isinstance(result, Exception) or folder is None:
            self._pending.difference_update(keys)
            return
        gen, rows = result
        if gen != self.w._generation:  # noqa: SLF001
            return
        results: list[tuple[str, str, list[Face]]] = []
        for item, signature, found in rows:
            if found is None:
                continue  # unreadable: tried again next time
            faces = [Face(0, folder, item, signature, f.box, f.landmarks, f.score, f.vector, f.crop)
                     for f in found]
            results.append((item, signature, faces))
        store = self.store

        def save() -> list[Face]:
            from laica.core.faces import FACES_VERSION

            return store.add_analysis(folder, results, FACES_VERSION)

        def done(stored: object) -> None:
            self._pending.difference_update(keys)
            if folder != self.folder or not isinstance(stored, list):
                return
            for item, signature, _f in results:
                self.analysed[item] = signature
                for old in [f for f in self.faces.values() if f.item == item]:
                    del self.faces[old.id]
            for f in stored:
                self.faces[f.id] = f
            self.recompute(suggest=not self._pending)

        self._submit(save, done)

    def _submit(self, fn: Callable[[], object], done: Callable[[object], None] | None = None) -> None:
        """Ordered write off the GUI thread (the window's persist queue); ``done`` on the GUI."""
        future: Future[object] = self.w._persist_queue.submit(fn)  # noqa: SLF001
        if done is not None:
            bridge = self.w.bridge
            future.add_done_callback(
                lambda f: bridge.post(done, f.exception() if f.exception() is not None else f.result()))

    # -- derived state ---------------------------------------------------------------------

    def recompute(self, suggest: bool = False) -> None:
        """Suggestions (rule 3), clusters (rule 2) and who is in which photo; then the UI.

        Large folders are computed on a worker thread (a few hundred ms for thousands of faces);
        a result overtaken by a newer change is dropped.
        """
        self._epoch += 1
        epoch = self._epoch
        faces = list(self.faces.values())
        order = {k: i for i, k in enumerate(self.w.model.keys())}
        examples = self.matching() if suggest else {}
        rejections = set(self.rejections)

        def work() -> tuple[list[Face], list[list[Face]], dict[int, str], dict[str, set[str]], dict[str, set[str]]]:
            changed = fz.suggest(faces, examples, rejections) if examples else []
            by_id = {f.id: f for f in faces}
            for f in changed:
                by_id[f.id] = f
            current = list(by_id.values())
            groups = fz.clusters(current, order)
            cluster_of = fz.cluster_keys(groups)
            persons, suggested = fz.photo_persons(current, cluster_of)
            return changed, groups, cluster_of, persons, suggested

        def apply(result: object) -> None:
            if epoch != self._epoch or not isinstance(result, tuple):
                return
            changed, self.groups, self.cluster_of, self.item_persons, self.suggested_only = result
            if changed:
                for f in changed:
                    if f.id in self.faces:
                        self.faces[f.id] = f
                store = self.store
                self._submit(lambda: store.save_faces(changed))
            if self._adopt():
                self.recompute()
                return
            self.on_changed()

        if len(faces) <= ASYNC_FACES:
            apply(work())
        else:
            from laica.ui.qt_util import run_in_thread

            run_in_thread(self.w.bridge, work, apply)

    def _adopt(self) -> bool:
        """Once the folder is analysed, every group of alike unnamed faces joins the person
        library as "Unnamed person N" (rule 2a): it is recognised in other folders and can be
        renamed later. Automatic, so not in the undo history."""
        if self._pending or not self.active or self.folder is None or not any(len(g) > 1 for g in self.groups):
            return False
        persons, changed = fz.adopt_clusters(self.groups, [p.name for p in self.persons.values()],
                                             lambda: uuid.uuid4().hex)
        for f in changed:
            self.faces[f.id] = f
        for p in persons:
            self.persons[p.id] = p
        examples = {p.id: self._examples_for(p.id, set()) for p in persons}
        self.examples.update(examples)
        store = self.store

        def save() -> None:
            store.save_persons(persons)
            store.save_faces(changed)
            for pid, ex in examples.items():
                store.set_examples(pid, ex)

        self._submit(save)
        return True

    def persons_in(self, item: str) -> set[str]:
        return self.item_persons.get(item, set())

    def label(self, key: str) -> str:
        if key in self.persons:
            return self.persons[key].name
        if key.startswith("cluster:"):
            return f"New face group {key.split(':')[1]}"
        if key.startswith("face:"):
            return "Single face"
        return key

    def faces_of(self, key: str) -> list[Face]:
        """The faces of a person (in this folder), an unnamed cluster or a single face."""
        if key.startswith("cluster:"):
            return [f for f in self.faces.values() if self.cluster_of.get(f.id) == key]
        if key.startswith("face:"):  # a face in no group yet (the "Sort people" board)
            f = self.faces.get(int(key.split(":")[1]))
            return [f] if f is not None and f.state is FaceState.UNNAMED and not f.person_id else []
        return [f for f in self.faces.values() if f.person_id == key and f.state is not FaceState.IGNORED]

    # -- edits (through the shared history) --------------------------------------------------

    def apply(self, change: PeopleChange) -> bool:
        if self.w.history is None or (not change.faces_after and not change.persons_after
                                      and not change.persons_before):
            return False
        self.w.history.apply_people(change)
        return True

    def write(self, change: PeopleChange, undo: bool) -> None:
        """History hook: memory now, the database through the queue, examples re-chosen."""
        faces = change.faces_before if undo else change.faces_after
        persons_now = change.persons_before if undo else change.persons_after
        persons_gone = change.persons_after if undo else change.persons_before
        gone_ids = {p.id for p in persons_gone} - {p.id for p in persons_now}
        for f in faces:
            self.faces[f.id] = f
        for p in persons_now:
            self.persons[p.id] = p
        for pid in gone_ids:
            self.persons.pop(pid, None)
        if undo:
            self.rejections -= set(change.rejections_added)
        else:
            self.rejections |= set(change.rejections_added)
        # a merged-away person's faces in other folders go to the person it was merged into
        merged_into = {} if undo else {
            str(b.person_id): str(a.person_id) for b, a in zip(change.faces_before, change.faces_after, strict=False)
            if b.person_id in gone_ids and a.person_id and a.person_id not in gone_ids}
        touched = {f.person_id for f in (*change.faces_before, *change.faces_after) if f.person_id}
        touched |= {p.id for p in persons_now}
        touched -= gone_ids
        examples = {pid: self._examples_for(pid, gone_ids) for pid in touched if pid in self.persons}
        for pid in gone_ids:
            self.examples.pop(pid, None)
        self.examples.update(examples)
        store, rejections = self.store, change.rejections_added

        def save() -> None:
            store.save_persons(list(persons_now), removed_ids=sorted(gone_ids), merged_into=merged_into)
            store.save_faces(faces)
            if undo:
                store.remove_rejections(rejections)
            else:
                store.add_rejections(rejections)
            for pid, ex in examples.items():
                store.set_examples(pid, ex)

        self._submit(save)

    def changed(self, _change: PeopleChange, _undo: bool) -> None:
        self.recompute(suggest=True)

    def _examples_for(self, pid: str, merged_away: set[str]) -> list[ExampleFace]:
        """Re-choose a person's examples: kept examples from other folders plus this folder's
        named / confirmed faces (examples of faces no longer named here are dropped)."""
        here = [f for f in self.faces.values()
                if f.person_id == pid and f.state in (FaceState.NAMED, FaceState.CONFIRMED)]
        here_vectors = {f.vector for f in here}
        folder_faces = {f.vector for f in self.faces.values()}
        pool: list[ExampleFace] = [e for e in self.examples.get(pid, [])
                                   if e.vector in here_vectors or e.vector not in folder_faces]
        for other in merged_away:  # a merged-away person's examples go to the kept person
            pool.extend(replace(e, person_id=pid) for e in self.examples.get(other, []))
        known = {e.vector for e in pool}
        year = datetime.now().year
        for f in here:
            if f.vector not in known:
                it = self.w.model.item(f.item)
                y = it.capture_time.year if it is not None and it.capture_time else year
                pool.append(ExampleFace(pid, f.vector, y, f"{f.folder}:{f.item}"))
                known.add(f.vector)
        return fz.stored_examples(pool)

    def matching(self) -> dict[str, list[ExampleFace]]:
        """The examples recognition uses: up to ``EXAMPLES_MAX`` of each person's stored ones
        (all are stored while ``EXAMPLES_STORE_ALL`` is on); re-chosen only when they change."""
        out: dict[str, list[ExampleFace]] = {}
        for pid, ex in self.examples.items():
            cached = self._matching.get(pid)
            if cached is None or cached[0] is not ex:
                cached = (ex, fz.matching_examples(ex) if len(ex) > fz.EXAMPLES_MAX else list(ex))
                self._matching[pid] = cached
            out[pid] = cached[1]
        for pid in set(self._matching) - set(self.examples):
            del self._matching[pid]
        return out

    # -- commands used by the UI ---------------------------------------------------------------

    def name(self, key: str, name: str) -> str:
        """Name a cluster or a person's faces (or rename the person). Returns a message."""
        existing = next((p for p in self.persons.values() if p.name.casefold() == " ".join(name.split()).casefold()),
                        None)
        if key in self.persons:
            person = self.persons[key]
            if existing is not None and existing.id != person.id:
                return self.merge(person.id, existing.id)
            self.apply(fz.rename_person(person, name))
            return f"Renamed to {name}"
        faces = self.faces_of(key)
        if not faces:
            return "No faces to name"
        new = existing is None
        person = existing or self.store.new_person(name)
        self.apply(fz.name_faces(faces, person, new=new))
        return f"{len({f.item for f in faces})} photos named {person.name}"

    def merge_many(self, keys: Sequence[str], into: str) -> str:
        """Merge several rows (persons or face groups) into one person, in one undoable step.

        The row merged into is kept, except that a name the user gave wins over a placeholder
        ("Unnamed person N"): dropping Anna onto "Unnamed person 4" keeps Anna. A face group
        merged into nothing named yet becomes a new placeholder person.
        """
        rows = [k for k in dict.fromkeys([into, *keys]) if self.faces_of(k) or k in self.persons]
        if len(rows) < 2:
            return "Select two or more people to merge"

        def user_named(k: str) -> bool:
            return k in self.persons and not fz.is_auto_name(self.persons[k].name)

        keep_key = into if user_named(into) else next((k for k in rows if user_named(k)), into)
        new_person = keep_key not in self.persons
        keep = self.persons[keep_key] if not new_person else Person(
            uuid.uuid4().hex, fz.next_auto_names([p.name for p in self.persons.values()], 1)[0])
        before: list[Face] = []
        gone: list[Person] = []
        for k in rows:
            if k == keep_key and not new_person:
                continue
            before.extend(self.faces_of(k))
            if k in self.persons:
                gone.append(self.persons[k])
        after = tuple(replace(f, person_id=keep.id) if f.person_id  # named, confirmed or suggested
                      else replace(f, state=FaceState.NAMED, person_id=keep.id, similarity=None) for f in before)
        self.apply(PeopleChange(tuple(before), after, "Merge persons", tuple(gone),
                                (keep,) if new_person else ()))
        return f"{len(rows)} merged into {keep.name}"

    def move_faces_to(self, faces: Sequence[Face], name: str) -> str:
        """Declare faces to be another person (existing or new), e.g. to separate two persons that
        were merged by mistake. Faces of the open folder: one undoable step; faces of other folders
        are written directly (not undoable, the caller confirms). Examples follow the faces
        (``faces.split_examples``)."""
        name = " ".join(name.split())
        if not faces or not name:
            return "No faces to move"
        store = self.store
        target = next((p for p in self.persons.values() if p.name.casefold() == name.casefold()), None)
        if target is None:
            target = self.sync(lambda: store.person_by_name(name))
        new = target is None
        person = target or store.new_person(name)
        here = [f for f in faces if f.folder == self.folder and f.id in self.faces]
        elsewhere = [f for f in faces if not (f.folder == self.folder and f.id in self.faces)]
        sources = {f.person_id for f in faces if f.person_id and f.person_id != person.id}
        moved_vectors = [f.vector for f in faces]
        moved_ids = {f.id for f in faces}
        direct = new and (bool(elsewhere) or not here)  # the person exists outside the undo history

        def write_elsewhere() -> list[ExampleFace]:
            if direct:
                store.save_persons([person])
            if elsewhere:
                store.save_faces([replace(f, state=FaceState.NAMED, person_id=person.id, similarity=None)
                                  for f in elsewhere])
            examples = store.examples()
            gained: list[ExampleFace] = []
            for pid in sources:
                remaining = [f.vector for f in store.person_faces(pid) if f.id not in moved_ids]
                keep, move = fz.split_examples(examples.get(pid, []), moved_vectors, remaining)
                store.set_examples(pid, keep)
                gained.extend(replace(e, person_id=person.id) for e in move)
            have = examples.get(person.id, [])
            pool = list({e.vector: e for e in [*have, *gained, *(
                ExampleFace(person.id, f.vector, None, f"{f.folder}:{f.item}") for f in elsewhere)]}.values())
            if (gained or elsewhere) and (not new or direct):
                store.set_examples(person.id, fz.stored_examples(pool))
            return pool

        pool = self.sync(write_elsewhere)
        self.examples = self.sync(store.examples)
        if new and not direct and pool:
            self.examples[person.id] = pool  # saved with the person by the undoable step below
        if not new or direct:
            self.persons[person.id] = person
        if here:
            before = tuple(here)
            after = tuple(replace(f, state=FaceState.NAMED, person_id=person.id, similarity=None) for f in here)
            self.apply(PeopleChange(before, after, "Move faces", (), (person,) if new and not direct else ()))
        else:
            self.recompute(suggest=True)
        n = len(faces)
        where = f" ({len(elsewhere)} in other folders)" if elsewhere else ""
        return f"{n} face{'s' if n != 1 else ''} moved to {person.name}{where}"

    def merge(self, key: str, into: str) -> str:
        """Merge row ``key`` into row ``into`` (persons or clusters)."""
        if key in self.persons and into in self.persons:
            self.apply(fz.merge_persons(self.persons[into], self.persons[key], self.faces_of(key)))
            return f"Merged into {self.persons[into].name}"
        if into in self.persons:
            self.apply(fz.move_faces(self.faces_of(key), self.persons[into]))
            return f"Merged into {self.persons[into].name}"
        if key in self.persons:
            return self.merge(into, key)
        # two unnamed clusters: they become one when named; for now name them together
        return "Name one of the two clusters first, then merge the other into it"

    def ignore(self, key: str) -> str:
        """Ignore a row's faces in this folder. A placeholder-named person found nowhere else
        leaves the library with them (undoable); a person the user named stays."""
        faces = self.faces_of(key)
        if not faces:
            return "No faces to ignore"
        drop = None
        person = self.persons.get(key)
        if person is not None and fz.is_auto_name(person.name):
            store, folder = self.store, self.folder
            elsewhere = self.sync(lambda: [f for f, _n in store.person_folders(key) if f != folder])
            drop = None if elsewhere else person
        self.apply(fz.ignore_faces(faces, True, drop=drop))
        n = len(faces)
        return f"{n} face{'s' if n != 1 else ''} ignored" + (f" · {person.name} forgotten" if drop and person else "")

    def confirm(self, faces: Sequence[Face]) -> int:
        change = fz.confirm_faces(faces)
        self.apply(change)
        return len(change.faces_after)

    def reject(self, faces: Sequence[Face]) -> int:
        change = fz.reject_faces(faces)
        self.apply(change)
        return len(change.faces_after)

    def sync(self, fn: Callable[[], Any]) -> Any:
        """Run a database operation in order after queued writes and wait for it (dialogs)."""
        return self.w._persist_queue.submit(fn).result()  # noqa: SLF001

    def reload_library(self) -> None:
        """After a library merge: persons, examples and this folder's faces from the database."""
        folder = self.folder
        self.persons = {p.id: p for p in self.store.persons()}
        self.examples = self.store.examples()
        self.rejections = self.store.rejections()
        if folder is not None:
            self.faces = {f.id: f for f in self.store.faces(folder)}
        if self.w.history is not None:
            self.w.history.drop_people(set(), set())
        self.recompute(suggest=True)

    def drop_folder(self) -> None:
        """After "clear face data of this folder": forget it in memory and in the undo history;
        not analysed again in this session."""
        if self.folder is None:
            return
        ids = set(self.faces)
        self._cleared.add(self.folder)
        self.faces.clear()
        self.analysed.clear()
        self.rejections = {r for r in self.rejections if r[0] not in ids}
        if self.w.history is not None:
            self.w.history.drop_people(ids, set())
        self.recompute()

    def drop_person(self, pid: str) -> None:
        """After deleting a person (not undoable): memory and history forget it."""
        gone = [f for f in self.faces.values() if f.person_id == pid]
        ids = {f.id for f in gone}
        for f in gone:
            del self.faces[f.id]
            self.analysed.pop(f.item, None)  # analysed again: the faces come back unnamed
        self.persons.pop(pid, None)
        self.examples.pop(pid, None)
        self.rejections = {r for r in self.rejections if r[1] != pid and r[0] not in ids}
        if self.w.history is not None:
            self.w.history.drop_people(ids, {pid})
        self.recompute(suggest=True)

    def clear_everything(self) -> None:
        """After "clear all people data": nothing remains in memory or history."""
        ids = set(self.faces)
        pids = set(self.persons)
        self.faces.clear()
        self.analysed.clear()
        self.persons.clear()
        self.examples.clear()
        self.rejections.clear()
        if self.w.history is not None:
            self.w.history.drop_people(ids, pids)
        if self.folder is not None:
            self._cleared.add(self.folder)
        self.recompute()

    def faces_in_photo(self, item: str) -> list[Face]:
        return sorted((f for f in self.faces.values() if f.item == item), key=lambda f: f.box[0])


def session_items(session: FolderSession | None) -> list[Item]:
    return list(session.items) if session is not None else []
