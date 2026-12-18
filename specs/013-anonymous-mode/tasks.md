---
description: "Task list for feature 013: anonymous mode"
---

# Tasks: Anonymous Mode

**Input**: Design documents from `/specs/013-anonymous-mode/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/dataset-file.md,
contracts/trace-guarantees.md, contracts/keyboard-shortcuts.md, quickstart.md

**Tests**: Included: the guarantees of contracts/trace-guarantees.md are only credible as tests
(research A8). Every test runs with `LAICA_DATA_DIR` / `LAICA_CACHE_DIR` pointing into `tmp_path`;
the user's real LAICA data is never opened. Test photos are synthetic (`tests/helpers/trees.py`) or
copies of `testdata/`.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: US1 cull anonymously, US2 nothing flows in, US3 continue a dataset, US4 delete
  without trace

---

## Phase 1: Setup

**Purpose**: Baseline and the trace-test harness

- [X] T001 Record the baseline (`ruff check .`, `mypy`, `pytest`) in specs/013-anonymous-mode/checklists/validation.md (new file)
- [X] T002 [P] Trace helpers in tests/helpers/traces.py: `snapshot(dirs) -> dict[relpath, sha256]` over the data and cache folders, `diff(before, after, allowed=("models/", "coreml/"))`, `contains(dirs, needles)` (byte search for the folder path and photo names), and a fixture that sets `LAICA_DATA_DIR` / `LAICA_CACHE_DIR` to fresh temporary folders

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: The dataset file and the stores in anonymous mode; nothing in the window yet

**⚠️ CRITICAL**: No user story work can begin until this phase is complete

- [X] T003 Dataset identity in src/laica/core/anonymous.py (new, pure apart from SQLite): `DATASET_KIND`, `FORMAT = 1`, `DatasetIdentity`, `create_dataset(path, folder)`, `read_identity(path)` (refuses non-datasets: `NotADatasetError`), `set_folder(path, folder)`, `location_allowed(dataset, folder)` (not inside the folder tree, FR-011), with the keys of data-model.md `dataset_meta.kind`, `dataset_meta.format`, `dataset_meta.folder`, `dataset_meta.created`, `dataset_meta.people_schema`
- [X] T004 Anonymous mode of the catalog in src/laica/core/session_store.py: `SessionStore(path, *, anonymous=False, settings_from=None)`; anonymous uses `journal_mode=DELETE`, `synchronous=FULL`, `secure_delete=ON` (contracts/dataset-file.md "Storage rules"); creates `dataset_meta`; `get_setting` overlay per data-model.md "Settings overlay" (never `recent.folders`, `export.last_target_parent` from `settings_from`); `set_setting` writes only to the dataset; `settings_from` is only ever read
- [X] T005 Embedded mode of the people store in src/laica/core/people_store.py: `PeopleStore(path, *, embedded=False)`; embedded keeps its schema version in `dataset_meta.people_schema` (data-model.md) instead of `user_version`, uses the rollback journal and `secure_delete`; "clear all" in embedded mode deletes rows (never the file)
- [X] T006 Memory-only thumbnails in src/laica/imaging/decode_pool.py and src/laica/imaging/thumbnail_cache.py: a `None` cache directory decodes without any disk read or write (`thumbnail_task`, the descriptor / panorama / quality tasks that take `cache_dir`, `ThumbnailCache.discard`); normal mode unchanged
- [X] T007 [P] Unit tests in tests/unit/test_anonymous_dataset.py: create / identify / refuse a non-dataset; catalog and people tables in one file without name clashes; after closing both stores the directory holds only the dataset file (no `-wal`, `-shm`, `-journal`); settings overlay (dataset value, general value, default; folder-specific keys never from general; general store byte-identical after `set_setting`); location inside the folder refused
- [X] T008 [P] Tests for memory-only thumbnails in tests/unit/test_decode_pool.py (`cache_dir=None`: result produced, no file created anywhere under the cache fixture)

**Checkpoint**: A dataset file can hold a complete session; normal stores behave as before

---

## Phase 3: User Story 1 - Cull a folder anonymously (Priority: P1) 🎯 MVP

**Goal**: Open a folder anonymously into a chosen dataset file; everything works; nothing is
written to LAICA's data or cache folders

**Independent Test**: The trace test: a full anonymous session leaves the data and cache folders
byte-identical apart from model files (SC-001)

### Tests for User Story 1

- [X] T009 [P] [US1] UI tests in tests/ui/test_anonymous_mode.py: open anonymously (dialogs replaced by test hooks), title and status bar show "Anonymous", marks / ratings / groups / analysis stubs land in the dataset file; the trace test of contracts/trace-guarantees.md (obligations 1 and 3) around a full session with close; recent folders and reopen-last unchanged; location inside the folder refused

### Implementation for User Story 1

- [X] T010 [US1] Session mode on the window in src/laica/ui/main_window.py: `anonymous`, `dataset_path`, the general `SessionStore` kept as `general_store`; `enter_anonymous(path, folder)` swaps `self.store` (and every controller holding a store reference: people, rejects, subjects, descriptions, history, settings dialog) to the dataset store and `thumb_cache_dir` to `None` (data-model.md "Session mode"); `leave_anonymous()` swaps back after closing the session; regenerate src/laica/ui/window/base.py
- [X] T011 [US1] People in anonymous mode in src/laica/ui/people.py: use the embedded `PeopleStore` of the dataset (its persons and examples are the dataset's own, so no examples from other folders and no writes to the general library; no separate `library_enabled` flag is needed), consent read and stored in the dataset (research A5)
- [X] T012 [US1] Opening anonymously in src/laica/ui/window/folder.py: `open_anonymous_folder()` (choose folder; choose the dataset file with a neutral default name "Anonymous dataset <date>.laica" in a non-native Qt dialog without saved history, research A7; refuse a location inside the folder; confirm replacing an existing file, never merge), then `open_folder` with the dataset store; in anonymous mode skip `_remember_recent`, `_maybe_offer_restore` and any general-store write
- [X] T013 [US1] Actions `file.open_anonymous` (Mod+Alt+O) and `status.anonymous` (Mod+Shift+Y) per contracts/keyboard-shortcuts.md in src/laica/ui/main_window.py and the File menu; "Anonymous" in the window title and an "Anonymous" status item with its detail box (dataset path, what is stored where) in src/laica/ui/status_items.py
- [X] T014 [US1] Audit every write outside the session in src/laica/ui/ (preferences written through `self.store` now go to the dataset; `export.last_target_parent` in src/laica/ui/window/decisions.py and src/laica/ui/settings_dialog.py; window geometry; anything calling `app_data_dir` / `app_cache_dir`) and route or suppress it in anonymous mode; list the result in contracts/trace-guarantees.md
- [X] T015 [US1] Contract rows for `file.open_anonymous`, `status.anonymous` in tests/ui/test_shortcut_contract.py

**Checkpoint**: US1 works on its own: anonymous culling with no trace in LAICA's folders

---

## Phase 4: User Story 2 - Nothing flows in from the general data (Priority: P1)

**Goal**: An anonymous dataset starts empty, whatever the general catalog and the person library
know about the folder

**Independent Test**: Cull a folder normally (marks, names), open it anonymously: nothing marked,
no names, no restore offer; the dataset has no general rows (SC-003)

- [X] T016 [P] [US2] Inflow tests in tests/ui/test_anonymous_mode.py (contracts/trace-guarantees.md obligation 2): general decisions, groups, descriptors, faces and named people for the folder; anonymous open shows none, no restore banner, no library names; afterwards the folder opened normally shows nothing of the anonymous session (FR-013)
- [X] T017 [US2] Make sure no general store is consulted for folder data in anonymous mode: `_maybe_offer_restore` and fingerprint matching against other sessions off, `PeopleController.matching` without library examples, the "All folders" people view limited to the dataset, in src/laica/ui/window/folder.py, src/laica/ui/people.py and src/laica/ui/people_board.py

**Checkpoint**: US1 + US2 give the full separation the user asked for

---

## Phase 5: User Story 3 - Continue an anonymous dataset later (Priority: P2)

**Goal**: Reopen a dataset file and continue; locate a moved folder

**Independent Test**: Cull, close, reopen the dataset: everything back (SC-005); move the folder,
reopen: asked to locate it, then continues

- [X] T018 [P] [US3] Tests in tests/ui/test_anonymous_mode.py: reopen restores decisions and groups; moved folder → locate (hook) → `dataset_meta.folder` updated and items matched within the dataset only; a non-dataset file refused with nothing written to it; a newer format is refused with a message (simpler than a read-only session; contract updated)
- [X] T019 [US3] `open_anonymous_dataset()` in src/laica/ui/window/folder.py: choose the file (non-native dialog, research A7), `read_identity`, folder from data-model.md `dataset_meta.folder`; missing folder → ask to locate it, `set_folder`, reconcile through the dataset store's moved-folder matching only (contracts/dataset-file.md "Reopening")
- [X] T020 [US3] Action `file.open_dataset` (Mod+Alt+Shift+O) in src/laica/ui/main_window.py and the File menu; command-line option `--anonymous-dataset FILE` in src/laica/app.py (never recorded anywhere); contract rows in tests/ui/test_shortcut_contract.py

---

## Phase 6: User Story 4 - Delete the dataset, no trace left (Priority: P2)

**Goal**: One confirmed action ends the dataset; deleting the file leaves no trace in LAICA

**Independent Test**: Delete after a full session: the file and its journal are gone; the data and
cache folders contain neither the folder path nor any photo name (SC-002)

- [X] T021 [P] [US4] Tests in tests/unit/test_anonymous_dataset.py (`delete_dataset` overwrites and removes the file and a leftover journal) and tests/ui/test_anonymous_mode.py (contracts/trace-guarantees.md obligation 4 and SC-002: delete from the window after a full session, then `contains(data, cache, [folder path, photo names]) == []`)
- [X] T022 [US4] `delete_dataset(path)` in src/laica/core/anonymous.py per contracts/dataset-file.md "Deleting" (zeros, `fsync`, unlink, journal too); only `core/anonymous.py` removes dataset files (extend tests/unit/test_removal_isolation.py so this stays the only new remover and never touches photo folders)
- [X] T023 [US4] Action `file.delete_dataset` (Mod+Alt+Shift+Delete) in src/laica/ui/main_window.py, enabled only in anonymous mode: confirmation dialog (what is deleted, the storage note of research A9), close the session, `leave_anonymous()`, delete; contract row in tests/ui/test_shortcut_contract.py

**Checkpoint**: All stories work independently

---

## Phase 7: Polish & Cross-Cutting Concerns

- [X] T024 [P] Perf: P1 in anonymous mode (first thumbnails without the disk cache, rollback journal) in tests/perf/test_budgets.py (SC-004); record in specs/013-anonymous-mode/checklists/validation.md
- [X] T025 [P] Docs: help chapter "Anonymous mode" in src/laica/ui/help_content.py (what is stored where, reopening, deleting, operating-system traces and the storage note), README.md guarantee, CLAUDE.md (dataset file, store swap, memory-only thumbnails, the trace test as the guard for new writers)
- [X] T026 Full checks (`ruff check .`, `mypy`, `pytest`, `pytest -m samples`) and the normal-mode regression (FR-013); record in specs/013-anonymous-mode/checklists/validation.md
- [ ] T027 Walkthrough N1–N6 of specs/013-anonymous-mode/quickstart.md with the user (Claude renders only offscreen; the user runs the app)

---

## Phase 8: User Story 5 - See and delete everything LAICA stored (Priority: P2)

Added 2026-12-18 at the user's request (spec US5, FR-014, FR-015).

- [X] T028 [US5] Inventory and reset in src/laica/platform/app_files.py (known names only in the data and cache folders, a database with its temporary files as one entry, anything else marked not LAICA's; `delete_all` needs the word "confirm", overwrites databases, can keep models); exception in pyproject.toml and tests/unit/test_removal_isolation.py (user request); tests in tests/unit/test_app_files.py
- [X] T029 [US5] Settings ▸ Storage page in src/laica/ui/settings_dialog.py (list, sizes, show folders, "Delete all LAICA data…") and the dialog in src/laica/ui/reset_dialog.py (warning, list, keep-models switch, typed word)
- [X] T030 [US5] Action `app.delete_all_data` (Mod+Alt+Shift+R, File menu) and `MainWindow.delete_all_data` in src/laica/ui/main_window.py (shutdown, close the stores, delete, close LAICA); contract row; tests in tests/ui/test_reset_all.py
- [X] T031 [US5] Docs: help chapter 12, README guarantee, CLAUDE.md rule exception, contracts/keyboard-shortcuts.md

---

## Dependencies & Execution Order

- **Setup (Phase 1)** → **Foundational (Phase 2)** → user stories.
- **US1** (P1) first: the store swap and the guards everything else builds on.
- **US2** (P1) needs US1's swap (T010–T012).
- **US3** (P2) needs US1 (opening with a dataset store); independent of US2.
- **US4** (P2) needs T003 / T010 (delete needs a dataset and the swap back); independent of US2, US3.
- **Polish** after the stories it documents or measures.

### Within each story

Tests first (they fail), then core (`core/`), then window.

## Parallel Examples

- Phase 2: T003, T005, T006 touch different files; T007 and T008 alongside once the signatures are set.
- US1: T009 first; T011 and T013 in parallel with T012 (different files) after T010.
- US3 and US4 can run in parallel after US1.

## Implementation Strategy

1. **MVP**: Phases 1–3 (US1): anonymous culling with no trace.
2. Add US2 (no inflow): with US1 the complete separation the user asked for.
3. Add US3 (continue) and US4 (delete).
4. Polish: perf, docs, regression, walkthrough.
