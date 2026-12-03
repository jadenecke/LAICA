---

description: "Task list for feature 005: face recognition and person search"
---

# Tasks: Face Recognition and Person Search

**Input**: Design documents from `/specs/005-face-recognition/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md),
[data-model.md](data-model.md), [contracts/](contracts/), [quickstart.md](quickstart.md)

**Tests**: Included (the project works test-first; the constitution and the privacy contract
require deletion and offline guarantees to be tested). Recognition logic is tested with
**synthetic face vectors**; calibration on real photos comes **at the end** (user request), with
the user's own photos or a public dataset kept outside the repository (Phase 8).

**Organization**: by user story — US1 → US2 (P1), US4 → US3 (P2; deletion before cross-folder
recognition, since the library and its clearing are needed to trust recognition), US5 (P3).

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: User story from spec.md (US1–US5)
- Paths are relative to the repository root (single project, `src/laica`, `tests`)

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Dependency, bundled models, licences

- [X] T001 Confirm the baseline is green on branch `005-face-recognition` (`.venv/bin/ruff check .`, `.venv/bin/mypy src/laica/core`, `.venv/bin/pytest`) and record it in specs/005-face-recognition/checklists/validation.md
- [X] T002 Add `opencv-python-headless>=4.10` to `dependencies` in pyproject.toml, install it into `.venv`, and check that `cv2.FaceDetectorYN` and `cv2.FaceRecognizerSF` exist on this platform
- [X] T003 Download `face_detection_yunet_2023mar.onnx` and `face_recognition_sface_2021dec.onnx` from the OpenCV model zoo (development time only, never at run time) into src/laica/models/, add them as package data in pyproject.toml, and record their sizes and SHA-256 checksums in specs/005-face-recognition/contracts/licenses.md (research F1; use the int8 SFace variant only if the fp32 file is unreasonably large, and note the choice)
- [X] T004 [P] Create src/laica/licenses/ with the licence texts LAICA ships (Apache-2.0, MIT, BSD-3-Clause, LGPL-2.1, LGPL-3.0, PSF-2.0, MIT-CMU, CDDL-1.0, GCC runtime exception note), the YuNet and SFace LICENSE files and copyright lines, and OpenCV's third-party notice from the installed wheel; add the folder as package data (contracts/licenses.md "Obligations")
- [X] T005 [P] Create the synthetic face-vector helper tests/helpers/face_vectors.py: `person(seed)` returns a unit 128-d centre, `faces(person, n, spread)` returns noisy unit vectors around it (same person cosine ≈ 0.6–0.9, different persons ≈ 0–0.3), plus `look_alike(person, sim)` for margin tests

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Types, the people database, the model wrapper, the analysis task, consent gating

**⚠️ CRITICAL**: No user story work can begin until this phase is complete

- [X] T006 [P] Write tests for the people database in tests/unit/test_people_store.py: schema creation, person / face / example / rejection round-trips, `faces.enabled` and `faces.consent` settings with their defaults (data-model.md Settings), a face invalidated by a changed item signature (data-model.md FolderFace.signature), cascade deletes, and the file living in the per-user data dir (never next to photos)
- [X] T007 [P] Write tests for the model wrapper in tests/unit/test_face_models.py: models load from package data with matching SHA-256; a synthetic image without faces gives none; detection output is converted to fractions of the photo (data-model.md FolderFace.box, FolderFace.landmarks) and filtered by `MIN_FACE_PX`, `MIN_SCORE`, `MAX_FACES` (contracts/recognition-rules.md); a description has 128 float32 values (data-model.md FolderFace.vector); no network access (pytest-socket)
- [X] T008 Add the feature types to src/laica/core/models.py: `FaceState` (data-model.md FolderFace.state), `Face`, `Person`, `ExampleFace`, `PeopleChange`; Person.name validation per data-model.md Person.name (1–120 characters, trimmed, unique case-insensitively)
- [X] T009 Implement src/laica/core/people_store.py: `people.sqlite3` in `platform/paths.app_data_dir()` (add `people_db_path()` to src/laica/platform/paths.py), tables of data-model.md (person, example_face, face, rejection, folder_analysis, people_setting), `PRAGMA secure_delete = ON`, thread-safe like `SessionStore`, read / write of persons, faces (data-model.md FolderFace fields), examples (data-model.md ExampleFace.vector, ExampleFace.year, ExampleFace.source), rejections, folder analysis (data-model.md FolderAnalysis), settings
- [X] T010 Implement src/laica/imaging/face_models.py: one `FaceDetectorYN` and `FaceRecognizerSF` per process (lazy), OpenCL target when available else CPU (research F2), `analyse(image) -> list[FoundFace]` on a `DETECT_EDGE` preview with alignment and a 96 px JPEG crop (data-model.md FolderFace.crop), constants from contracts/recognition-rules.md
- [X] T011 Add `face_batch_task(items, folder, cache_dir)` to src/laica/imaging/decode_pool.py: loads each item's upright preview at `DETECT_EDGE` (load_preview), runs `face_models.analyse`, returns per item the faces with the item signature; never raises for one item
- [X] T012 Schedule face analysis in src/laica/ui/main_window.py: only when `faces.enabled` and consent `given`; after the descriptors at `Priority.ANALYSIS`, batched, cancellable, resuming per folder (data-model.md FolderAnalysis.analysed_items); results stored through a people-store write queue (like `_persist_queue`)
- [X] T013 Implement the one-time consent dialog src/laica/ui/face_consent.py (FR-018a, contracts/privacy-and-deletion.md rule 2): shown before the first analysis while consent is `unknown`; "Allow" sets `given`, "Don't analyse faces" sets `declined` and `faces.enabled = false`; registered with the shortcut registry (Enter / Escape)
- [X] T014 [P] Write tests for the gating in tests/ui/test_face_consent.py: no face task before the answer, none after declining, analysis after allowing, the explanation again when switching on later

**Checkpoint**: opening a folder (after consent) stores faces in `people.sqlite3`; nothing else visible yet

---

## Phase 3: User Story 1 - Name the people in a shoot (Priority: P1) 🎯 MVP

**Goal**: Faces are grouped into clusters in a People section of the sidebar; the user names,
merges, moves and ignores them; names go into the person library; all undoable.

**Independent Test**: Open a folder with faces of three people (generated vectors through the store
in tests; real faces by hand); name each cluster; the library lists three persons with counts.

### Tests for User Story 1 ⚠️

- [X] T015 [P] [US1] Write clustering tests in tests/unit/test_faces.py with tests/helpers/face_vectors.py: three persons → three clusters; no chaining across look-alikes (`CLUSTER_MEAN`); one-face clusters under "Other faces"; deterministic numbering by first appearance (contracts/recognition-rules.md rule 2)
- [X] T016 [P] [US1] Write edit and undo tests in tests/unit/test_history_people.py: name a cluster (new / existing person, data-model.md Person.name uniqueness), merge, move a face, remove a face, ignore and un-ignore; each one `PeopleChange` in the shared history; example faces re-chosen after naming (data-model.md ExampleFace, rule 4)
- [X] T017 [P] [US1] Write UI tests in tests/ui/test_people_section.py: the sidebar People section lists persons and clusters with sample crops and counts, highlights the current photo's persons; Shift+P focuses it; F2 names, M merges, Delete ignores, Escape returns; Mod+Z undoes (keys sent with tests/ui/conftest.py `press`)

### Implementation for User Story 1

- [X] T018 [US1] Implement clustering and example selection in src/laica/core/faces.py (pure, mypy strict): `clusters(faces)` per contracts/recognition-rules.md rule 2, `choose_examples(vectors, years)` by farthest-point selection up to `EXAMPLES_MAX` (data-model.md ExampleFace), `FACES_VERSION`
- [X] T019 [US1] Implement the people edits in src/laica/core/faces.py returning `PeopleChange`s (data-model.md FolderFace.state transitions): name, merge, move, remove, ignore / un-ignore
- [X] T020 [US1] Add `PeopleChange` to the history union in src/laica/core/history.py, written through to the people store, with an `on_people_change` callback like stacks
- [X] T021 [US1] Implement the People section src/laica/ui/people_section.py (a compact list in the sidebar: crop, name or "Unnamed person n", photo count; highlight for the current photo; context P) and add it to src/laica/ui/sidebar.py
- [X] T022 [US1] Register `people.focus`, `people.name`, `people.merge_next`, `people.ignore`, `people.leave` in src/laica/ui/shortcuts.py and src/laica/ui/main_window.py with the context P (contracts/keyboard-shortcuts.md), contract rows in tests/ui/test_shortcut_contract.py, key hints for P in src/laica/ui/key_hints.py
- [X] T023 [US1] Wire it up in src/laica/ui/main_window.py: load the folder's faces with the session, recompute clusters after each analysis batch and each edit, keep `PeopleRole` on the gallery model (src/laica/ui/gallery_model.py) up to date

**Checkpoint**: US1 usable: clusters, naming, merging, ignoring, undo, persons in the library

---

## Phase 4: User Story 2 - Find the photos of a person (Priority: P1)

**Goal**: Filter the gallery and the large view by persons (together / either), by key, from the
People section and by typing a name.

**Independent Test**: With named persons, filter by one, by two together, by two either; compare
with a hand-made list; Escape clears.

### Tests for User Story 2 ⚠️

- [X] T024 [P] [US2] Write filter tests in tests/unit/test_person_filter.py: `PersonFilter` ALL / ANY over items' faces (data-model.md Gallery person_filter), suggested faces count and are flagged (clarification Q1, research F9), ignored / rejected never count, a stack or group matches when any frame does (FR-007), unnamed clusters searchable (FR-008)
- [X] T025 [P] [US2] Write UI tests in tests/ui/test_person_filter.py: Enter / Shift+Enter / Alt+Enter in the People section, Mod+F with partial names, Mod+9 toggles, combined with mark / rating / type filters, Escape and chips clear, result in ≤ 1 s for 1,000 photos (SC-003, generated faces)

### Implementation for User Story 2

- [X] T026 [US2] Implement `PersonFilter` and `photo_persons(faces)` in src/laica/core/faces.py (research F9)
- [X] T027 [US2] Add the person filter to `GalleryFilterProxy` in src/laica/ui/gallery_model.py (with stacks and groups per FR-007) and a person chip with the filter label in src/laica/ui/sidebar.py / `update_filter_label` in src/laica/ui/main_window.py
- [X] T028 [US2] Implement the name search field src/laica/ui/person_find.py (Mod+F; completes names and "Unnamed person n"; Enter / Shift+Enter / Alt+Enter) and register `people.find`, `people.filter_toggle`, `people.filter_this` with contract rows
- [X] T029 [US2] Draw a small person badge (count, "?" when only suggested) on thumbnails in src/laica/ui/gallery_delegate.py, switchable with the type badges preference

**Checkpoint**: US1 + US2 = the MVP: name the people of a shoot and find their photos

---

## Phase 5: User Story 4 - Edit and clear the person library (Priority: P2)

**Goal**: One library for all folders: rename, merge, delete persons, see their folders and open
one filtered; clear a folder's faces or everything — final and verifiable.

**Independent Test**: Delete a person and scan the database files for remnants; clear all and
check the files are new; open a person's other folder filtered.

### Tests for User Story 4 ⚠️

- [X] T030 [P] [US4] Write deletion tests in tests/unit/test_people_deletion.py per contracts/privacy-and-deletion.md "Test obligations": after delete person no row and no byte pattern of the name, vectors or crops in `people.sqlite3`, `-wal`, `-shm`; after clear folder the folder's faces are gone and persons keep their examples (data-model.md ExampleFace); after clear all the files are new and empty; nothing in `sessions.sqlite3`, the thumbnail cache or photo folders
- [X] T031 [P] [US4] Write UI tests in tests/ui/test_person_library.py: Mod+Shift+P opens the library (context B); rename (F2), merge (M), delete (Delete) with a confirmation that says it cannot be undone; a person's folders with counts, Enter opens one filtered to the person; Clear all people data reports what was removed; history entries touching removed data are dropped

### Implementation for User Story 4

- [X] T032 [US4] Implement `delete_person`, `clear_folder` and `clear_all` in src/laica/core/people_store.py exactly as data-model.md "Deletion guarantees" (secure_delete, WAL TRUNCATE checkpoint; clear all = close, delete the three files, recreate), returning counts for the report; mark the affected photos for re-analysis (data-model.md FolderAnalysis)
- [X] T033 [US4] Implement the person library dialog src/laica/ui/person_library.py (context B: list of persons with sample face cut on the fly or placeholder, faces, folders with counts; rename, merge, delete, open folder filtered, clear all) and register `people.library`, `library.*` keys with contract rows
- [X] T034 [US4] Add the People menu to src/laica/ui/main_window.py (library, find, filter, confirm, clear face data of this folder, face recognition on / off) and the face-recognition switch plus "Clear all people data" to src/laica/ui/settings_dialog.py; switching on with consent not given shows the explanation (T013)
- [X] T035 [US4] Drop undo entries and in-memory caches (crops, `PeopleRole`) that touch deleted data in src/laica/core/history.py and src/laica/ui/main_window.py (contracts/privacy-and-deletion.md rule 7)

**Checkpoint**: deletion is complete and verified; the library is editable

---

## Phase 6: User Story 3 - Recognise known persons in new folders (Priority: P2)

**Goal**: Persons from earlier folders are suggested (marked) on matching faces; the user confirms
or rejects singly or per person; rejections are remembered.

**Independent Test**: Name two persons in folder A (generated vectors); open folder B with the same
persons and a stranger: both suggested, the stranger not; confirm, reject, undo.

### Tests for User Story 3 ⚠️

- [X] T036 [P] [US3] Write matching tests in tests/unit/test_faces_matching.py: `MATCH_SIM` and `MATCH_MARGIN` (look-alikes stay unnamed), rejections never re-suggested, NAMED / CONFIRMED / IGNORED never changed (contracts/recognition-rules.md rule 3), confirming adds examples (rule 4), deterministic results
- [X] T037 [P] [US3] Write UI tests in tests/ui/test_people_recognition.py: suggestions shown with "?" in the People section and badges, Y confirms in the current photo, Shift+Y confirms all of a person, "Not this person" rejects and is remembered after reopening, all undoable

### Implementation for User Story 3

- [X] T038 [US3] Implement `suggest(faces, persons_examples, rejections)` in src/laica/core/faces.py (contracts/recognition-rules.md rule 3) and the confirm / reject edits (data-model.md FolderFace.state, FolderFace.similarity, Rejection)
- [X] T039 [US3] Run recognition in src/laica/ui/main_window.py after each analysis batch and whenever persons or examples change (rename / merge / delete), store suggestions, refresh the People section and the filter
- [X] T040 [US3] Register `people.confirm`, `people.confirm_person`, `people.reject` (no default key) with contract rows and right-click menu entries on photos in src/laica/ui/main_window.py

**Checkpoint**: the library works across folders

---

## Phase 7: User Story 5 - See who is in a photo (Priority: P3)

**Goal**: The People section shows who is in the current photo; the large view shows face frames
on request and lets the user name, correct or ignore a face there.

**Independent Test**: Large view on a photo with two named persons and a stranger: names in the
sidebar, frames with names / "?", correcting one face.

- [X] T041 [P] [US5] Write UI tests in tests/ui/test_face_frames.py: Shift+F toggles frames in the large view (context L), frames follow zoom and pan, clicking a frame offers name / correct / ignore / not this person
- [X] T042 [US5] Draw face frames in src/laica/ui/loupe_view.py from data-model.md FolderFace.box (fractions → image rect), with names, "?" for suggestions, "+" for unnamed; frame menu actions call the people edits; register `people.frames`

---

## Phase 8: Polish, Licences, Calibration (at the end, user request)

- [X] T043 [P] Write tests/unit/test_licenses.py (contracts/licenses.md "Checks"): every runtime dependency in pyproject.toml and every file in src/laica/models/ has a row in contracts/licenses.md and in the About dialog's list; every licence named there has its text in src/laica/licenses/
- [X] T044 Update the About dialog list `LICENCES` / `_DISTRIBUTIONS` in src/laica/ui/help_content.py with OpenCV (Apache-2.0), FFmpeg in the OpenCV wheel (LGPL-2.1), YuNet (MIT), SFace (Apache-2.0), and a "Licences…" button that shows the texts from src/laica/licenses/
- [X] T045 [P] Add people to the Quick Start in src/laica/ui/help_content.py (keys as `{key:<action id>}`; that faces stay on this computer and how to delete them)
- [X] T046 [P] Add perf budget P11 to tests/perf/test_budgets.py: face analysis of 1,000 photos ≤ 10 min (SC-004, generated images with faces from the detector's own test pattern or skipped without), no GUI stall > 50 ms meanwhile, person filter ≤ 1 s, naming / merging / confirming ≤ 100 ms
- [X] T047 [P] Add a people-report tool tests/tools/people_report.py (like tests/tools/stack_report.py): analyses one or more folders headless with a temporary people database, applies the names from an expected list (`expected.json`: file → names) for the first folder(s), recognises the rest, and prints found / missed / wrong per person and a threshold sweep for `CLUSTER_SIM`, `CLUSTER_MEAN`, `MATCH_SIM`, `MATCH_MARGIN`
- [X] T048 [P] Update CLAUDE.md (feature 005 modules, people.sqlite3, deletion rules, licences folder) and README.md (privacy statement and licences section)
- [X] T049 Run `.venv/bin/ruff check .`, `.venv/bin/mypy src/laica/core`, `.venv/bin/pytest`, `.venv/bin/pytest tests/perf -m perf`; record results in specs/005-face-recognition/checklists/validation.md
- [ ] T050 **Calibration on real photos (user)**: the user provides `testdata/people/` (own photos of the same people across several shoots, with `expected.json`) or, for a first check, a locally downloaded public dataset (see validation.md "Calibration data"); run tests/tools/people_report.py, adjust the constants in contracts/recognition-rules.md if needed (bump `FACES_VERSION`), add the opt-in test tests/integration/test_people_samples.py (`@pytest.mark.samples`, SC-002: ≥ 90 % found and named, ≤ 2 % wrong) and record the outcome in validation.md. Nothing of the data is committed
  - Partial result 2026-12-03 (a private sample set of labelled faces, not committed): faces of one photo are never one cluster; `CLUSTER_SIM`/`CLUSTER_MEAN` 0.45/0.40 → 0.30/0.30 (merges needed in the largest shoot 53 → 20, 1 wrong face; 0.25 mixes look-alikes). Suggestions: within a shoot 98 % found at 20 examples; 50 or all examples gave more wrong suggestions across shoots, so `EXAMPLES_MAX` stays 20; `MATCH_SIM`/`MATCH_MARGIN` unchanged. No `FACES_VERSION` bump (clusters are recomputed, not stored).
- [ ] T051 Walk through quickstart.md Q1–Q14 by hand and record the outcome in specs/005-face-recognition/checklists/validation.md

---

## Dependencies & Execution Order

- **Setup (Phase 1)** → **Foundational (Phase 2)** → stories
- **US1 (Phase 3)**: after Foundational
- **US2 (Phase 4)**: after US1 (filters need persons and clusters)
- **US4 (Phase 5)**: after US1 (the library and deletion work on persons); independent of US2
- **US3 (Phase 6)**: after US1 and US4 (examples, deletion triggers re-recognition)
- **US5 (Phase 7)**: after US1; uses US3's suggestions when present
- **Polish (Phase 8)**: last; T050 (calibration) needs the report tool T047 and the user's data

Within a story: tests first (failing), then core (src/laica/core/faces.py, people_store.py) →
imaging → UI → wiring. Same-file tasks run in order (faces.py: T018 → T019 → T026 → T038;
main_window.py: T012 → T023 → T034 → T035 → T039 → T040).

## Parallel Opportunities

- Setup: T004, T005
- Foundational tests: T006, T007, T014
- US1 tests: T015, T016, T017; US2 tests: T024, T025; US4 tests: T030, T031; US3 tests: T036, T037
- Polish: T043, T045, T046, T047, T048

## Parallel Example: User Story 4

```text
Tests together:  T030 (test_people_deletion.py) ‖ T031 (test_person_library.py)
Then:            T032 (people_store.py) → T033 (person_library.py) ‖ T035 (history.py caches)
```

## Implementation Strategy

1. Phases 1–2, then **US1 + US2 = MVP**: name the people of a shoot and find their photos
2. US4: the library and complete, verified deletion (before cross-folder recognition)
3. US3: recognition across folders (suggestions)
4. US5: face frames in the large view
5. Polish; **calibration on real photos last** (T050), then the hands-on walkthrough (T051)
6. Commit after each story; never commit `testdata/` or downloaded datasets
