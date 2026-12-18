# Implementation Plan: Anonymous Mode

**Branch**: `013-anonymous-mode` | **Date**: 2026-12-17 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/013-anonymous-mode/spec.md`

## Summary

An anonymous session culls one folder with one SQLite **dataset file** at a place the user
chooses. The file holds the same catalog schema as the general catalog (one folder session) plus
the people tables of `people.sqlite3`, embedded, and a small `dataset_meta` table that marks it as
an anonymous dataset. While the session lasts, the window's `store` and `people` store are the
dataset's; the general catalog is used only to *read* the user's settings as starting values
(an overlay that never writes back), and the people controller runs without the person library.
Everything that would otherwise write elsewhere is switched off or routed into memory: the
thumbnail disk cache (workers get no cache directory), recent folders, "reopen last folder", the
moved-folder restore, and the export folder memory. The file uses a rollback journal
(no `-wal` / `-shm` companions) with `secure_delete`, so it is a single file whenever no write is in
progress; "Delete this anonymous dataset" overwrites and removes it. A trace test snapshots
LAICA's data and cache folders before and after a full anonymous session
([research](research.md)).

## Technical Context

**Language/Version**: Python 3.12

**Primary Dependencies**: PySide6, sqlite3 (stdlib); no new dependency

**Storage**: the anonymous dataset file (SQLite, rollback journal, `secure_delete=ON`): catalog
schema v7 + people schema + `dataset_meta`; the general catalog and `people.sqlite3` untouched

**Testing**: pytest (unit: dataset creation / identity / embedded people / single file / delete;
UI: open anonymously, no general writes, no inflow, reopen, moved folder, delete; trace test over
the data and cache directories via `LAICA_DATA_DIR` / `LAICA_CACHE_DIR`); perf P1 in anonymous mode

**Target Platform**: macOS, Windows, Linux desktop

**Project Type**: desktop app

**Performance Goals**: first thumbnails as in a first normal opening (P1 ≤ 3 s, SC-004); no disk
thumbnail cache, so reopening a dataset decodes again like a first opening

**Constraints**: zero writes to LAICA's data/cache folders except model files (FR-003, FR-006);
zero reads of folder data from the general stores (FR-004); one file at rest (FR-005); nothing
written into the photo folder (FR-011); normal mode unchanged (FR-013)

**Scale/Scope**: one folder (tree, feature 012) per dataset; ~15 source files touched

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Check | Status |
|-----------|-------|--------|
| I. Strictly Local | The dataset is a local file at a place the user picks; no network | ✅ |
| II. Suggest, Never Decide | Same suggestions inside the session; nothing decided for the user | ✅ |
| III. No Silent Deletion | Photos: unchanged (Finish with confirmation). The dataset file is deleted only by the user's confirmed "Delete this anonymous dataset" | ✅ |
| IV. Fast and Responsive | Same pipeline; thumbnails in memory only (first-open speed, P1 re-measured); store I/O stays off the GUI thread | ✅ |
| V. CPU-First | Unchanged | ✅ |
| VI. Stack-Aware | Unchanged | ✅ |
| VII. Keyboard-First | New actions with shortcuts ([contract](contracts/keyboard-shortcuts.md)) | ✅ |
| VIII. Portability | SQLite file, `pathlib`; no platform-specific storage | ✅ |
| IX. Minimal Design | Two menu entries, an "Anonymous" badge in title and status bar | ✅ |

**Post-design re-check (after Phase 1)**: unchanged; all gates pass. No Complexity Tracking entries.

## Design

- `core/anonymous.py` (new, pure): `DATASET_KIND`, `create_dataset(path, folder)`,
  `read_identity(path) -> DatasetIdentity` (kind, format version, folder path, created), checks
  (`is_dataset`, location not inside the folder), `delete_dataset(path)` (overwrite with zeros,
  `fsync`, unlink, journal file too).
- `core/session_store.py`: `SessionStore(path, *, anonymous=False, settings_from=None)`. Anonymous:
  `journal_mode=DELETE`, `secure_delete=ON`, `dataset_meta` table; `get_setting` falls back to
  `settings_from` (read-only reads of the general store) when the dataset has no own value;
  `set_setting` writes into the dataset only. Folder-key normalisation unchanged.
- `core/people_store.py`: `PeopleStore(path, *, embedded=False)`; embedded keeps its schema version
  in `dataset_meta` (the file's `user_version` belongs to the catalog schema) and uses the rollback
  journal; table names do not collide (checked by a test).
- `ui/people.py`: `library_enabled` flag; anonymous sessions: no examples from other folders, no
  writes of names into a library, consent stored in the dataset.
- `ui/window/folder.py` + `main_window.py`: `open_anonymous_folder()` (choose folder, choose file
  with a neutral default name, refuse a location inside the folder, replace-or-cancel for an
  existing dataset), `open_anonymous_dataset()` (identity check, locate a moved folder),
  `delete_anonymous_dataset()`, `leave_anonymous()` (back to the general stores when a normal folder
  is opened). In anonymous mode: no `_remember_recent`, no reopen-last state, no moved-folder
  restore, no `export.last_target_parent` in the general store, thumbnail cache directory `None`.
- `imaging/decode_pool.py` / `thumbnail_cache.py`: a `None` cache directory means decode without
  any disk cache (the GUI keeps the in-memory copies as today).
- `ui/main_window.py` title and `ui/status_items.py`: "Anonymous" badge with a detail box (dataset
  path, delete action key).
- `app.py`: `--anonymous-dataset FILE` command-line option (opens that dataset; never recorded).
- Docs: help chapter "Anonymous mode" (what is and is not covered, OS traces), README guarantee,
  `CLAUDE.md`.

## Project Structure

### Documentation (this feature)

```text
specs/013-anonymous-mode/
├── spec.md
├── plan.md              # this file
├── research.md          # A1–A9
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── dataset-file.md        # the file: kind, tables, journal, identity, delete
│   ├── trace-guarantees.md    # what is written / read where, the trace test
│   └── keyboard-shortcuts.md  # new actions
├── checklists/
│   └── requirements.md
└── tasks.md             # /speckit-tasks
```

### Source Code (repository root)

```text
src/laica/
├── core/anonymous.py          # dataset identity, create / read / delete
├── core/session_store.py      # anonymous mode: journal, meta, settings overlay
├── core/people_store.py       # embedded mode
├── imaging/decode_pool.py     # cache_dir None = memory only
├── imaging/thumbnail_cache.py
├── ui/people.py               # library off
├── ui/status_items.py         # Anonymous badge
├── ui/window/folder.py        # open / reopen / delete / leave anonymous
├── ui/main_window.py          # actions, title, store switching, guards (recent, restore, export)
└── app.py                     # --anonymous-dataset

tests/
├── unit/test_anonymous_dataset.py
├── ui/test_anonymous_mode.py
└── perf/test_budgets.py       # P1 anonymous
```

**Structure Decision**: Existing single-project layout. The dataset is the existing stores in a
different file and mode, so every feature keeps working without per-feature anonymous code; only
the places that write outside the session (caches, recent lists, cross-folder people, restore) get
guards.

## Complexity Tracking

None.
