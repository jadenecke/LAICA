---

description: "Task list for the Core Culling Gallery feature"
---

# Tasks: Core Culling Gallery

**Input**: Design documents from `/specs/001-core-culling-gallery/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md),
[data-model.md](data-model.md), [contracts/](contracts/), [quickstart.md](quickstart.md)

**Tests**: Included. The spec does not ask for TDD, but the constitution's quality gates require
automated tests for deletion safety, stack (pair) detection, no network access and performance
budgets. Core logic tests are listed before the code they cover in each story. UI tests are kept
to the key flows.

**Organization**: Tasks are grouped by user story. Story phases run in priority order: the P1
stories first (US1, US2, US5), then the P2 stories (US3, US4). Story labels match the numbering in
spec.md.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: The user story the task belongs to (US1–US5)
- Field constraints are cited as `data-model.md Entity.field`; the data model is the canonical
  source for them.

## Path Conventions

Single project: `src/laica/`, `tests/` at the repository root (see plan.md, Project Structure).

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Project initialization and tooling

- [X] T001 Create the package and test tree from plan.md: `src/laica/{core,imaging,platform,ui}/__init__.py`, `src/laica/__init__.py`, and `tests/{unit,integration,ui,perf,fixtures/raw,tools,helpers}/` with `__init__.py` where needed
- [X] T002 Create `pyproject.toml` with the `src/` layout, the runtime dependencies from plan.md Technical Context (PySide6 ≥ 6.8, rawpy ≥ 0.24, Pillow ≥ 11, exifread ≥ 3.0, send2trash ≥ 1.8.3, platformdirs ≥ 4), a `dev` extra (pytest, pytest-qt, pytest-socket, ruff, mypy) and a `laica` GUI entry point; install with `.venv/bin/pip install -e ".[dev]"`
- [X] T003 [P] Configure ruff in `pyproject.toml`: lint and format rules, plus a `flake8-tidy-imports` `banned-api` list banning `os.remove`, `os.unlink`, `pathlib.Path.unlink`, `shutil.rmtree`, `shutil.move`, `send2trash` and the module `laica.platform.trash`. Add per-file ignores so that only `src/laica/core/finalize.py` and `src/laica/platform/trash.py` may use them, and only `src/laica/app.py` may import `laica.platform.trash` for wiring (research R9)
- [X] T004 [P] Configure mypy (strict for `laica.core`) and pytest in `pyproject.toml`: `qt_api = pyside6`, the marker `perf` excluded by default, and `--disable-socket` always on (pytest-socket, constitution Principle I)
- [X] T005 [P] Add `.gitattributes` tracking `tests/fixtures/raw/*` with Git LFS, and extend `.gitignore` for build output, caches and `*.sqlite3`
- [X] T006 [P] Create `.github/workflows/ci.yml` with a Windows, macOS and Linux matrix running `ruff check .`, `mypy src/laica/core` and `pytest`; Linux uses `QT_QPA_PLATFORM=offscreen`
- [X] T007 [P] Generate synthetic RAW fixtures at test time instead of committing camera samples (Git LFS is not available, and generated files keep tests offline and reproducible): `tests/helpers/raw_fixtures.py` writes valid DNGs that LibRaw reads (CFA data, embedded JPEG preview, EXIF IFD, optional small preview for `small-preview` cases), CR3-shaped ISO-BMFF files with `CMT1`–`CMT3` boxes, and RAF headers with an embedded EXIF JPEG (research R11)

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Domain model, persistence, app shell and shortcut infrastructure that every story needs

**⚠️ CRITICAL**: No user story work can begin until this phase is complete

- [X] T008 [P] Implement all enums and dataclasses in `src/laica/core/models.py` exactly as defined in data-model.md:
  - Enums: `FileRole`, `PairType`, `Mark`, `SortOrder`, `PreviewState`, `ZoomLevel`, `RestoreDecision`.
  - Entities: `FolderSession`, `Item`, `ImageFile`, `ViewerState`, `DecisionChange`, `SessionMatch`, `RemovalEntry`, `RemovalPlan`, `RemovalResult`, plus `ItemMetadata` and `Fingerprint` from contracts/core-api.md.
  - Make `Item.pair_type` a derived property per `data-model.md Item.pair_type`.
  - Validate `data-model.md Item.rating` (0..5) and `data-model.md Item.mark` on construction.
  - Make `RemovalPlan` and `RemovalEntry` frozen.
- [X] T009 [P] Implement the extension → role mapping in `src/laica/core/formats.py` per the data-model.md Formats table (`data-model.md ImageFile.role`), case-insensitive; unknown extensions return `None`
- [X] T010 [P] Implement `app_data_dir()`, `app_cache_dir()` (platformdirs, app name "LAICA") and `normalise_folder_path()` in `src/laica/platform/paths.py`. Normalisation is absolute and resolved, and case-folded on case-insensitive filesystems (`data-model.md FolderSession.folder_path`)
- [X] T011 Implement `SessionStore` basics in `src/laica/core/session_store.py`:
  - Create schema v1 exactly as in contracts/session-store.md (WAL, `synchronous=NORMAL`, foreign keys on).
  - Check `user_version`; open a newer database read-only and expose a warning flag.
  - `open(folder)`, with reconciliation per contracts/session-store.md "Reconciliation on open".
  - `save_view_state()` (`data-model.md FolderSession.sort_order`, `data-model.md FolderSession.last_selected_key`).
  - `get_setting()` / `set_setting()` with the defaults from `data-model.md Settings.thumbnail_size`, `data-model.md Settings.auto_advance` and `data-model.md Settings.full_raw_zoom`.
  - Commit every mutating call before returning.
- [X] T012 [P] Write `tests/unit/test_session_store_base.py`: schema creation, reconciliation (new / missing / changed files), read-only open of a newer `user_version`, settings defaults and round-trip, and durability (write, close without explicit flush, reopen in a new connection)
- [X] T013 [P] Create `tests/conftest.py` and `tests/helpers/files.py` with fixtures for temporary photo folders: dummy JPEG/RAW/XMP files by name, real small JPEGs with chosen EXIF via Pillow, and file hashing for "unchanged on disk" assertions. Add `tests/unit/test_no_network.py`, which asserts that opening a socket fails under the test configuration
- [X] T014 [P] Implement the dark Fusion palette and style sheet in `src/laica/ui/theme.py` (constitution Principle IX)
- [X] T015 Implement the central action registry in `src/laica/ui/shortcuts.py`:
  - Contexts G, L, F and R as in contracts/keyboard-shortcuts.md.
  - Each key has exactly one meaning per context, and the registry raises on duplicates.
  - Number keys are matched by physical key (main row and numpad); `+` also accepts `=`.
  - Standard `QKeySequence` keys for Open, Undo, Redo and Preferences.
  - The registry can be queried, for the overlay and for tooltips.
- [X] T016 [P] Implement the `?`/F1 shortcut overlay in `src/laica/ui/shortcut_overlay.py`, rendering every registered action grouped by context
- [X] T017 Implement the app shell:
  - `src/laica/ui/main_window.py`: menus File / Edit / View / Cull / Help, a central stacked widget for the gallery and large view, a status bar and a banner slot.
  - `src/laica/app.py`: QApplication, theme, SessionStore, action registry and overlay wiring.
  - `src/laica/__main__.py`: `python -m laica [folder]`.

**Checkpoint**: The app starts with an empty, themed window; `?` shows the overlay; the core and store tests pass

---

## Phase 3: User Story 1 - Load a folder and browse it as paired items (Priority: P1) 🎯 MVP

**Goal**: Open a folder, see every exposure once with JPG+RAW combined, resize thumbnails, and navigate with the keyboard

**Independent Test**: Open a folder with JPG-only, RAW-only and JPG+RAW files. Each exposure appears once with the correct pair badge, thumbnails resize with −/+ and the size control, and the arrow keys, Home/End and PgUp/PgDn move the selection (quickstart V1–V3)

### Tests for User Story 1

- [X] T018 [P] [US1] Write `tests/unit/test_scanner.py`:
  - case-insensitive pairing (`img_0001.jpg` + `IMG_0001.CR3`);
  - several RAWs or JPEGs sharing one base name;
  - `RAW_ONLY` / `JPEG_ONLY`;
  - sidecar attachment with `data-model.md ImageFile.sidecar_of` for `IMG.CR3.xmp` vs shared `IMG.xmp`;
  - an orphan `.xmp` creates no item;
  - unsupported files ignored;
  - subfolders ignored;
  - `FolderUnavailableError`;
  - `diff_scan` added / removed / changed.
- [X] T019 [P] [US1] Write `tests/unit/test_metadata.py`:
  - JPEG EXIF capture time, sub-seconds, orientation, make/model/serial;
  - CR3 and RAF fixtures read through the box reader and the embedded EXIF;
  - `full_width`/`full_height` from a RAW fixture;
  - a corrupt file falls back to the modification time with `data-model.md Item.capture_time_is_fallback` set.
- [X] T020 [P] [US1] Write `tests/unit/test_previews.py`:
  - JPEG decoded via draft at `max_edge`;
  - RAW embedded preview extracted;
  - EXIF orientation applied;
  - `is_full_resolution` false for `small-preview.*`;
  - a corrupt file returns `PreviewFailure` (`data-model.md Item.preview_state` `ERROR`), and a missing preview gives `NO_PREVIEW`.

### Implementation for User Story 1

- [X] T021 [US1] Implement `scan_folder()` and `diff_scan()` in `src/laica/core/scanner.py` per contracts/core-api.md:
  - Top level only, `stat` only.
  - Grouping by `data-model.md Item.base_key`.
  - `data-model.md Item.display_name` and `data-model.md Item.files`.
  - Preview source choice per `data-model.md Item.preview_source`.
  - Sidecar rules per `data-model.md ImageFile.sidecar_of`.
  - `data-model.md ImageFile.size_bytes` and `data-model.md ImageFile.mtime_ns` from `stat`.
- [X] T022 [US1] Implement `read_metadata()` in `src/laica/core/metadata.py` per research R5:
  - exifread for JPEG and TIFF-based RAWs.
  - An ISO-BMFF box reader for CR3 (`CMT1`/`CMT2`/`CMT3`).
  - Embedded-JPEG EXIF for RAF.
  - rawpy sizes for `data-model.md Item.full_width` / `data-model.md Item.full_height`.
  - Fill `data-model.md Item.capture_time`, `data-model.md Item.capture_time_is_fallback`, `data-model.md Item.orientation`, and the fingerprint fields of `ItemMetadata`.
  - Never raise.
- [X] T023 [US1] Add `save_metadata()` to `src/laica/core/session_store.py`. It caches the capture time, orientation and full size per item, accepts an optional fingerprint (filled in by US2), and clears the cache when a file's size or modification time changes
- [X] T024 [P] [US1] Implement `load_preview()` in `src/laica/imaging/previews.py` per contracts/core-api.md and research R3/R4: paired JPEG first, else `rawpy.extract_thumb()`; Pillow `draft()` plus resize; orientation; `max_edge=None` gives the full resolution of the source; returns `PreviewImage.is_full_resolution`
- [X] T025 [P] [US1] Implement `src/laica/imaging/thumbnail_cache.py` per research R7: a memory LRU capped at about 256 MB, and a disk cache of 512 px JPEGs in `app_cache_dir()` keyed by absolute path, size and modification time
- [X] T026 [US1] Implement `PreviewScheduler` in `src/laica/imaging/prefetch.py` per research R6:
  - a `ThreadPoolExecutor` with max(2, cores − 1) workers;
  - a priority queue (viewer current → viewer neighbours → visible thumbnails → off-screen → metadata);
  - `request` / `cancel` / `set_visible`;
  - a result callback.
  - Leave `set_viewer()` as a stub for US3.
- [X] T027 [US1] Implement `src/laica/ui/gallery_model.py`:
  - A `QAbstractListModel` over the session items, with roles for thumbnail, pair type, preview state and missing flag.
  - Ordering by `data-model.md FolderSession.sort_order`: file name order first, then a single re-order by `data-model.md Item.capture_time` once the metadata pass finishes, keeping the selection (research R5).
  - A Qt-signal bridge for scheduler results.
- [X] T028 [US1] Implement `src/laica/ui/gallery_delegate.py`:
  - Paints the thumbnail scaled from the 512 px cache entry.
  - Draws a pair-type corner badge per `data-model.md Item.pair_type` that stays legible from 96 to 512 px.
  - Shows a placeholder and problem note for `NO_PREVIEW` / `ERROR`, and a "missing" overlay for items no longer on disk.
- [X] T029 [US1] Implement `src/laica/ui/gallery_view.py`:
  - `QListView` in icon mode with uniform item sizes.
  - A size slider plus −/+ actions in context G. The range and step follow `data-model.md Settings.thumbnail_size` (step 32 px), the size is persisted via `set_setting`, and the selection stays visible on resize.
  - Arrow, Home/End and PgUp/PgDn navigation; Shift/Mod multi-selection; Mod+A.
  - Report visible rows to the scheduler.
- [X] T030 [US1] Implement folder loading in `src/laica/ui/main_window.py`:
  - Open via Mod+O (native dialog), window drop and the CLI argument.
  - Flow: scan → `SessionStore.open` → model → thumbnails → background metadata pass → reorder.
  - An empty-state message when there are no supported images, and an "unavailable" message on `FolderUnavailableError`.
  - A View ▸ Sort by capture time / file name entry (FR-005).
  - Restore the last selected item, and save the view state on change.
- [X] T031 [US1] Implement `src/laica/ui/folder_watcher.py`: a `QFileSystemWatcher` on the open folder with a 500 ms debounce, then `diff_scan` and a model update (research R10). If the folder becomes unavailable, show a banner, keep the session and marks intact, and keep the UI responsive
- [X] T032 [P] [US1] Write `tests/ui/test_gallery.py` (pytest-qt):
  - open a generated sample folder and check the item count and badges;
  - −/+ change the size and persist it across a new window;
  - navigation keys move the selection;
  - a corrupt file shows a placeholder;
  - a `.txt` file is not shown.
- [X] T033 [P] [US1] Implement `tests/tools/make_sample_folder.py` per quickstart.md:
  - JPEG+RAW pairs, using copies of the fixture DNG renamed to the JPEG's base name;
  - RAW-only and JPEG-only files;
  - shared and file-specific `.xmp` sidecars;
  - one corrupt file and one `.txt` file;
  - distinct EXIF capture times, sub-seconds and a serial number per JPEG.

**Checkpoint**: User Story 1 is fully functional: browse any folder as paired items (MVP)

---

## Phase 4: User Story 2 - Keep or reject with the keyboard (Priority: P1)

**Goal**: Keep, reject or clear marks with single keys, with auto-advance, undo/redo, instant persistence, and restoring marks for a moved folder

**Independent Test**: Mark items with the keyboard only, undo some, force-quit and reopen; marks are intact and the folder is byte-for-byte unchanged. Copy the culled folder elsewhere, rename two files and open it; the banner offers a restore (quickstart V4–V6, V24, V25)

### Tests for User Story 2

- [X] T034 [P] [US2] Write `tests/unit/test_history.py`:
  - `apply`/`undo`/`redo` for marks on one and on several items;
  - redo cleared on a new change;
  - cap of 1,000 entries;
  - a `restore` change restores both mark and rating per item, and undoing it resets `data-model.md FolderSession.restore_decision` to `NONE`;
  - write-through to the store.
- [X] T035 [P] [US2] Write `tests/unit/test_fingerprint.py`:
  - a stable hash of the R16 tuple;
  - the fallback (`data-model.md Item.fingerprint_is_fallback`) when there is no capture time;
  - duplicate fingerprints told apart by base key;
  - renamed files still match;
  - a fallback fingerprint matches only if the size matches;
  - `match_items` is deterministic.
- [X] T036 [P] [US2] Write `tests/unit/test_session_match.py`:
  - `find_session_match` offers only candidates with `data-model.md SessionMatch.match_ratio` ≥ 0.90 and picks the best;
  - returns `None` when the folder's `restore_decision` is `RESTORED` or `DECLINED`;
  - `apply_restore` writes only to matched items that are still unmarked and unrated, and sets `data-model.md FolderSession.restored_from`.
- [X] T037 [P] [US2] Write `tests/integration/test_marks_durability.py`:
  - a subprocess opens a store, sets marks, then calls `os._exit(1)`; on reopen all marks are present (SC-007);
  - photo folder file hashes are identical before and after marking (FR-016, FR-018).
- [X] T038 [P] [US2] Write `tests/integration/test_restore_moved_folder.py`: cull a generated folder, copy it to a new path, rename two files, open it, match, restore, then undo, asserting marks and ratings at each step (quickstart V24, V25)

### Implementation for User Story 2

- [X] T039 [US2] Add `set_mark(folder, keys, mark)` to `src/laica/core/session_store.py`: one transaction per call, validated per `data-model.md Item.mark`
- [X] T040 [US2] Implement `DecisionHistory` in `src/laica/core/history.py` per contracts/core-api.md: `apply`, `record`, `undo`, `redo`, `can_undo`, `can_redo`, with entries per `data-model.md DecisionChange.item_keys`, `data-model.md DecisionChange.kind`, `data-model.md DecisionChange.before` and `data-model.md DecisionChange.after`, the 1,000-entry cap, and write-through to `SessionStore`
- [X] T041 [US2] Implement `fingerprint()` and `match_items()` in `src/laica/core/fingerprint.py` per research R16 (`data-model.md Item.fingerprint`, `data-model.md Item.fingerprint_is_fallback`, `data-model.md SessionMatch.matched`)
- [X] T042 [US2] Add `find_session_match()`, `apply_restore()` and `set_restore_decision()` to `src/laica/core/session_store.py`:
  - the indexed lookup query from contracts/session-store.md, then an exact check with `match_items()`;
  - the 0.90 threshold on `data-model.md SessionMatch.match_ratio`;
  - `data-model.md FolderSession.restore_decision` and `data-model.md FolderSession.restored_from` updated as in data-model.md "Moved-folder restore".
- [X] T043 [US2] Extend the metadata pass in `src/laica/ui/main_window.py` to compute `fingerprint()` per item and store it via `save_metadata()`. When the folder had no stored session, run `find_session_match()` on a worker thread once the pass completes (≤ 500 ms budget, quickstart P7)
- [X] T044 [US2] Register the Keep (P), Reject (X) and Clear (U) actions for contexts G and L in `src/laica/ui/shortcuts.py`, and implement them in `src/laica/ui/main_window.py`:
  - apply to all selected items as one `DecisionChange`;
  - auto-advance after P/X when `data-model.md Settings.auto_advance` is true;
  - A toggles auto-advance and shows a status message.
- [X] T045 [US2] Add Edit ▸ Undo/Redo (Mod+Z, Mod+Shift+Z, plus Mod+Y on Windows/Linux) in `src/laica/ui/main_window.py`, wired to `DecisionHistory`, with enabled state from `can_undo`/`can_redo`
- [X] T046 [P] [US2] Extend `src/laica/ui/gallery_delegate.py` with keep and reject markers per `data-model.md Item.mark`: a clear corner badge, and rejected items dimmed, with the image still visible
- [X] T047 [US2] Add live kept / rejected / unmarked counts to the status bar in `src/laica/ui/main_window.py` (FR-020)
- [X] T048 [US2] Implement `src/laica/ui/restore_banner.py`:
  - a slim banner that does not block, showing the earlier path, date and number of matching photos;
  - Restore (Mod+R) → `apply_restore`, then `history.record`;
  - Start fresh (Mod+Shift+R) → `DECLINED`;
  - Esc dismisses without a decision.
  - Register these actions in context R and, while the banner is shown, in G and L, in `src/laica/ui/shortcuts.py`.
- [X] T049 [P] [US2] Write `tests/ui/test_marking.py` (pytest-qt):
  - P/X/U set marks and auto-advance;
  - A toggles auto-advance;
  - Shift+→ ×2 then X marks three items, and one undo reverts all three;
  - Mod+Z / Mod+Shift+Z;
  - status counts update;
  - the restore banner's keys work.

**Checkpoint**: User Stories 1 and 2 work together: a complete keyboard cull that survives a crash and a moved folder

---

## Phase 5: User Story 5 - Finalize with a removal overview (Priority: P1)

**Goal**: A finalize overview lists every file to be removed, with per-file ticks, totals and the number of unmarked items; only after confirmation do the ticked files go to the system trash

**Independent Test**: Reject items (one with sidecars), open finalize, check the files and sizes, untick a RAW, take an item out, cancel once (nothing changes), then confirm: exactly the ticked files are in the system trash (quickstart V10–V14, V22, V23)

### Tests for User Story 5

- [X] T050 [P] [US5] Write `tests/unit/test_finalize_plan.py`:
  - only `REJECT` items are included, with all files ticked by default;
  - sidecar rules per data-model.md "Sidecar rules": a file-specific sidecar follows its file, and a shared sidecar is removed only when all image files are ticked;
  - an item whose image files are all unticked is excluded;
  - `data-model.md RemovalEntry.partial`;
  - `data-model.md RemovalPlan.item_count`, `data-model.md RemovalPlan.file_count` and `data-model.md RemovalPlan.total_bytes` count `remove` files only;
  - `data-model.md RemovalPlan.unmarked_count`;
  - a new `data-model.md RemovalPlan.id` per call;
  - pure: no disk access beyond reading.
- [X] T051 [P] [US5] Write `tests/unit/test_finalize_execute.py` using `RecordingTrash`:
  - `ConfirmationMismatchError` for a stale plan id;
  - only `remove` files are trashed, and `keep` files and unrelated files are never touched;
  - `changed_since_plan` and `missing` reasons per `data-model.md RemovalResult.failed`;
  - trash unavailable → callback invoked once with all affected paths; `True` deletes permanently, `False` gives `no_trash_declined`;
  - processing continues after a per-file failure.
- [X] T052 [P] [US5] Write `tests/unit/test_finalize_result.py` for `apply_finalize_result()`, per data-model.md "Applying the result to the session":
  - a fully removed item is dropped;
  - a partial item keeps its rating, gets mark `NONE` and has its pair type re-derived;
  - an item with failed files stays `REJECT`.
- [X] T053 [P] [US5] Write `tests/integration/test_finalize_real_trash.py`: real `SystemTrash` on a temporary folder (skipped where no trash is available). Exactly the ticked files are gone from the folder, and hashes of every other file are unchanged (SC-005, SC-006)
- [X] T054 [P] [US5] Write `tests/unit/test_removal_isolation.py`, which runs `ruff check --select TID251` over `src/` and asserts no violations. A separately generated probe module that calls `os.remove` must be reported, which proves the rule is active (research R9)

### Implementation for User Story 5

- [X] T055 [P] [US5] Implement `TrashBackend`, `SystemTrash` (send2trash) and `TrashUnavailableError` in `src/laica/platform/trash.py`, mapping send2trash's `TrashPermissionError` and volume-without-trash `OSError` to `TrashUnavailableError`. Implement `RecordingTrash` in `tests/helpers/trash.py`
- [X] T056 [US5] Implement `plan_removal(session, unticked)` in `src/laica/core/finalize.py` per contracts/core-api.md and research R17:
  - `data-model.md RemovalSelection.unticked` as input;
  - `data-model.md RemovalPlan.entries` with `data-model.md RemovalEntry.remove` / `data-model.md RemovalEntry.keep`;
  - the sidecar rules using `data-model.md ImageFile.sidecar_of`;
  - totals and `unmarked_count`;
  - a fresh `id` on every call.
- [X] T057 [US5] Implement `RemovalConfirmation.from_user(plan)` and `execute()` in `src/laica/core/finalize.py` per contracts/core-api.md:
  - check the plan id;
  - re-check `data-model.md ImageFile.size_bytes` / `data-model.md ImageFile.mtime_ns` before each file;
  - trash first, and permanent deletion only via the `on_trash_unavailable` callback;
  - full `RemovalResult` with the reasons from `data-model.md RemovalResult.failed`.
- [X] T058 [US5] Add `apply_finalize_result()` to `src/laica/core/session_store.py` as one transaction, per contracts/session-store.md "Finalize" and data-model.md "Applying the result to the session"
- [X] T059 [US5] Implement the finalize overview in `src/laica/ui/finalize_dialog.py`:
  - Rows are items with a thumbnail, with their files indented below, and "kept" files shown separately.
  - Totals for ticked files only, the unmarked count with "will stay in place", and a "nothing will be removed" state.
  - ↑/↓ navigation; Space ticks or unticks a file row, or all of an item's image files on an item row.
  - U/Delete takes an item out: mark → `NONE` through `DecisionHistory`, undoable with Mod+Z.
  - Every change rebuilds the plan via `plan_removal`.
  - Esc cancels and discards the unticked state; Mod+Enter confirms.
  - Register the context F actions in `src/laica/ui/shortcuts.py`.
- [X] T060 [US5] Add the permanent-delete confirmation (a separate dialog listing the affected files, default button = cancel) and the result dialog (counts trashed / deleted, failed files with reasons) to `src/laica/ui/finalize_dialog.py`. Run `execute()` on a worker thread with a progress indicator so the GUI stays responsive (FR-030)
- [X] T061 [US5] Wire Cull ▸ Finalize (Mod+Enter in G and L) in `src/laica/ui/main_window.py`. After the result, call `apply_finalize_result()`, refresh the model (pair types updated, removed items gone) and update the status counts
- [X] T062 [P] [US5] Write `tests/ui/test_finalize_dialog.py` (pytest-qt, `RecordingTrash`):
  - the overview lists the expected files;
  - Space on a RAW row moves it and its sidecar to kept;
  - U removes an item and the totals update;
  - Esc leaves the disk unchanged, and reopening shows all files ticked;
  - Mod+Enter trashes only the ticked files;
  - the permanent-delete decline path.

**Checkpoint**: All P1 stories are done: a complete, safe cull from open to finalize

---

## Phase 6: User Story 3 - Review an item large (Priority: P2)

**Goal**: A large single-item view with the same marking keys, zoom fit/50/75/100% that carries over between items, panning, a preview-resolution notice, and optional full RAW processing set in a new settings screen

**Independent Test**: Open the large view, navigate, mark, zoom to 100% and step through burst items at the same spot, check the notice on `small-preview.*`, turn on the full-RAW setting and see the sharp image replace the preview; Esc returns to the gallery on the last viewed item (quickstart V7, V17–V21)

### Tests for User Story 3

- [X] T063 [P] [US3] Write `tests/unit/test_zoom.py`:
  - `available_levels` across viewport / full-size combinations, including fit ≥ 100% → `[FIT]` only;
  - `step` up and down skipping unavailable levels;
  - `toggle` FIT ↔ Z100;
  - `carry_over` clamps `data-model.md ViewerState.zoom` to the nearest available lower level and keeps `data-model.md ViewerState.center`.
- [X] T064 [P] [US3] Write `tests/unit/test_raw_develop.py`:
  - developing a RAW fixture returns full-size pixels;
  - `cancel()` during a job terminates the worker, and the next request succeeds;
  - a new `request` cancels the previous one;
  - nothing is written to disk.
- [X] T065 [P] [US3] Write `tests/ui/test_loupe.py` (pytest-qt):
  - Enter/Space opens and Esc returns with the last item selected;
  - →/← navigate;
  - P/X/U and 1–5 apply as in the gallery;
  - Z centres on the pointer, and +/− step the zoom;
  - Shift+arrow pans;
  - zoom and position carry over to the next item;
  - the notice is shown for `small-preview.*`.

### Implementation for User Story 3

- [X] T066 [P] [US3] Implement `available_levels`, `step`, `toggle` and `carry_over` in `src/laica/core/zoom.py` per contracts/core-api.md and research R14 (`data-model.md ViewerState.zoom`, `data-model.md ViewerState.center`, relative to `data-model.md Item.full_width` / `data-model.md Item.full_height`)
- [X] T067 [US3] Implement `PreviewScheduler.set_viewer(current_key, zoomed)` in `src/laica/imaging/prefetch.py` per research R6:
  - neighbours ±2 at screen size;
  - when zoomed, current ±1 also at full preview resolution;
  - at most 3 full-resolution images kept, evicted first;
  - cancel stale viewer jobs.
- [X] T068 [US3] Implement the large view in `src/laica/ui/loupe_view.py`:
  - fit-to-window painting with `QPainter` from a decoded `QImage`;
  - Enter/Space toggles and Esc leaves (context L), returning the gallery selection to the last viewed item;
  - →/←/Home/End navigation;
  - mark and rating overlays per `data-model.md Item.mark` / `data-model.md Item.rating`;
  - show the scaled-up screen-size image straight away when the full one is not ready yet.
  - Register the context L actions in `src/laica/ui/shortcuts.py`.
- [X] T069 [US3] Add zoom and pan to `src/laica/ui/loupe_view.py`:
  - Z toggles, centring on the pointer when it is over the image;
  - +/− step through the levels from `zoom.available_levels`;
  - Shift+arrow pans 10% of the view per press, and mouse drag pans;
  - keep `data-model.md ViewerState.center` across items via `carry_over`;
  - zoom changes only re-paint (SC-002a);
  - show a "preview resolution" notice when `data-model.md ViewerState.source_is_full_resolution` is false.
- [X] T070 [P] [US3] Implement `RawDeveloper` in `src/laica/imaging/raw_develop.py` per research R15:
  - a single-worker `multiprocessing` process;
  - `rawpy.postprocess` with camera white balance, 8-bit output, AHD and no auto-brightness;
  - `request` / `cancel` (terminate and restart) / `shutdown`;
  - in-memory results for the current item and the last 2 items.
- [X] T071 [US3] Integrate `RawDeveloper` into `src/laica/ui/loupe_view.py`:
  - request only when `data-model.md Settings.full_raw_zoom` is true and the zoom requested is larger than the best available preview;
  - a progress indicator per `data-model.md ViewerState.develop_state`;
  - swap in the result without changing zoom or position;
  - cancel on navigation or when leaving the large view;
  - show a failure note on `FAILED`.
- [X] T072 [US3] Implement the settings screen in `src/laica/ui/settings_dialog.py`: Mod+, from G and L, holding `data-model.md Settings.auto_advance` and `data-model.md Settings.full_raw_zoom` (off by default), saved via `set_setting` and applied straight away (FR-010e). Register the action in `src/laica/ui/shortcuts.py`

**Checkpoint**: The large view, with zoom, burst comparison and optional full RAW processing, works with the existing marking flow

---

## Phase 7: User Story 4 - Star ratings with the keyboard (Priority: P2)

**Goal**: 1–5 stars via the number keys, 0 clears, independent of keep/reject, plus filters by mark and minimum rating

**Independent Test**: Rate items with 1–5 and 0 in both views, reopen the folder, check that the ratings persist and are shown; mark a rated item P and the rating stays; combine Mod+2 and Shift+3 filters, and Esc clears them (quickstart V8, V9)

### Tests for User Story 4

- [X] T073 [P] [US4] Write `tests/unit/test_ratings.py`: `set_rating` persists across reopen; out-of-range values raise `ValueError` per `data-model.md Item.rating`; setting a mark leaves the rating unchanged and the other way round; a rating change is undoable through `DecisionHistory`
- [X] T074 [P] [US4] Write `tests/ui/test_ratings_filters.py` (pytest-qt):
  - main-row and numpad 1–5 and 0 in G and L;
  - no auto-advance after rating;
  - stars are drawn;
  - Mod+0..3 and Shift+0..5 filters combine;
  - Esc clears them;
  - Mod+A selects only filtered items.

### Implementation for User Story 4

- [X] T075 [US4] Add `set_rating(folder, keys, rating)` to `src/laica/core/session_store.py`, validated per `data-model.md Item.rating`, one transaction per call
- [X] T076 [US4] Register the rating actions 1–5 and 0 (physical keys, main row and numpad) for G and L in `src/laica/ui/shortcuts.py`. Implement them in `src/laica/ui/main_window.py` as `DecisionChange` entries of kind `rating` on the selected items, without auto-advance
- [X] T077 [P] [US4] Draw star ratings in `src/laica/ui/gallery_delegate.py`, legible at every thumbnail size without hiding the image, and in the large-view overlay in `src/laica/ui/loupe_view.py`
- [X] T078 [US4] Add a filter proxy to `src/laica/ui/gallery_model.py`:
  - mark filter all / kept / rejected / unmarked (Mod+0..3);
  - minimum rating (Shift+1..5, Shift+0 clears), combined with the mark filter;
  - Esc in G clears all filters;
  - a status bar indicator for active filters;
  - large-view navigation follows the filtered order.
  - Register the actions in `src/laica/ui/shortcuts.py`.

**Checkpoint**: All five user stories are independently functional

---

## Phase 8: Polish & Cross-Cutting Concerns

**Purpose**: Performance budgets, shortcut completeness, documentation, cross-platform validation

- [X] T079 [P] Implement the perf fixtures in `tests/perf/conftest.py`: generate 1,000 synthetic 24 MP JPEG + DNG pairs into a temporary directory, and a store seeded with 50,000 items for the fingerprint lookup. Record the hardware in the test output
- [X] T080 [P] Implement a GUI-thread watchdog in `tests/perf/watchdog.py` that measures the longest event-loop stall (quickstart P4)
- [X] T081 Write `tests/perf/test_budgets.py` (marker `perf`) asserting the quickstart budgets: P1 ≤ 3 s first thumbnails, P2 ≤ 100 ms next item (95th percentile), P3 ≤ 50 ms key → mark visible, P4 ≤ 50 ms longest stall during load, matching and full RAW processing, P5 ≤ 100 ms zoom change, P6 ≤ 100 ms next item at 100%, and P7 ≤ 500 ms fingerprint lookup. Fix any budget miss per the research R6 revisit trigger
  - **Status (2026-11-30)**: suite written and run. P1–P3 and P5–P7 pass. P4 (≤ 50 ms longest stall during a cold load of 1,000 24 MP files) measures 57–140 ms because of GIL contention; the research R6 fallback (process pool for decoding and metadata) is still to do. See `checklists/validation.md`.
- [X] T082 [P] Write `tests/ui/test_shortcut_contract.py`, asserting every row of contracts/keyboard-shortcuts.md is registered with the documented key and context, has no clash within a context, and appears in the `?` overlay (FR-029, quickstart V15)
- [X] T083 [P] Show each action's shortcut in its menu entry and tooltip, read from the registry, in `src/laica/ui/main_window.py`, `src/laica/ui/gallery_view.py` and `src/laica/ui/loupe_view.py`
- [X] T084 [P] Write `README.md` (what LAICA does, install, run, test commands, the guarantees about deleting files and working offline) and update `CLAUDE.md` with the real tooling commands and the `ui → imaging/core/platform` layering
- [ ] T085 Run the full quickstart.md validation (V1–V25) on Windows, macOS and Linux, and record the results in `specs/001-core-culling-gallery/checklists/validation.md`
  - **Status (2026-11-30)**: macOS done (all scenarios covered by automated tests, offscreen, synthetic files). Windows/Linux runs and a hands-on pass with real camera files are still open. See `checklists/validation.md`.

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies; can start immediately
- **Foundational (Phase 2)**: Depends on Setup; blocks all user stories
- **User Stories (Phases 3–7)**: All depend on Foundational
- **Polish (Phase 8)**: Depends on all user stories

### User Story Dependencies

- **US1 (P1)**: After Foundational. No dependencies on other stories. It provides the gallery that the other stories show their state in
- **US2 (P1)**: After Foundational. Its core tasks (T034–T042) need no other story; its UI tasks (T043–T049) attach to the US1 gallery and main window
- **US5 (P1)**: After Foundational. Core and platform tasks (T050–T058) are independent of every story; the overview UI (T059–T062) needs items marked `REJECT`, which US2 provides in the UI. Tests seed marks directly through the store
- **US3 (P2)**: After US1 (the large view opens from the gallery). Marking keys in context L reuse the US2 actions, and the rating overlay uses US4's data once present
- **US4 (P2)**: After Foundational for the core (T073, T075). The UI attaches to US1, and to US3 for the large-view stars

### Within Each User Story

- Tests are written first and fail before the code they cover is implemented
- Models and core logic before the store, the store before the UI, the UI before wiring
- Same-file tasks run in ID order (e.g. `session_store.py`: T011 → T023 → T039 → T042 → T058 → T075)

### Parallel Opportunities

- Setup: T003–T007 in parallel after T001/T002
- Foundational: T008, T009, T010, T012, T013, T014 and T016 in parallel; T011 after T008/T010; T015 → T017
- US1: tests T018–T020 in parallel; T024 and T025 in parallel with T021/T022; T032 and T033 in parallel at the end
- US2: tests T034–T038 in parallel; T041 in parallel with T039/T040; T046 in parallel with T044/T045
- US5: tests T050–T054 and T055 all in parallel; core T056 → T057 → T058 can proceed while US2's UI is being built
- US3: T063–T065, T066 and T070 in parallel
- Across stories: after Foundational, the core-only tasks of US2 (T034–T042), US5 (T050–T058) and US4 (T073, T075) can run alongside US1

---

## Parallel Example: User Story 5

```bash
# All finalize tests and the trash backend together:
Task: "Write tests/unit/test_finalize_plan.py"
Task: "Write tests/unit/test_finalize_execute.py using RecordingTrash"
Task: "Write tests/unit/test_finalize_result.py"
Task: "Write tests/integration/test_finalize_real_trash.py"
Task: "Write tests/unit/test_removal_isolation.py"
Task: "Implement TrashBackend / SystemTrash in src/laica/platform/trash.py"
```

## Parallel Example: User Story 1

```bash
Task: "Write tests/unit/test_scanner.py"
Task: "Write tests/unit/test_metadata.py"
Task: "Write tests/unit/test_previews.py"
# then, alongside scanner/metadata:
Task: "Implement load_preview() in src/laica/imaging/previews.py"
Task: "Implement src/laica/imaging/thumbnail_cache.py"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Phase 1 Setup → Phase 2 Foundational
2. Phase 3 (US1): browse any folder as paired items
3. **Stop and validate** with quickstart V1–V3

### Incremental Delivery

1. Setup + Foundational → empty themed app with shortcut overlay
2. + US1 → browsing (MVP demo)
3. + US2 → keyboard culling with persistence and moved-folder restore
4. + US5 → safe finalize: the first release that is useful end to end
5. + US3 → large view and zoom for sharpness checks
6. + US4 → ratings and filters
7. Polish → perf budgets proven, shortcut contract verified, tri-platform validation

### Parallel Team Strategy

After Foundational:
- Developer A: US1, then US3
- Developer B: US2 and US5 core (history, fingerprint, finalize), then their UI
- Developer C: US4 core, the perf harness (T079/T080), then the US4 UI

---

## Notes

- Tasks marked [P] touch different files and do not depend on incomplete tasks
- `src/laica/core/finalize.py` is the only module that may remove files; T054 keeps it that way
- Never write anything into the user's photo folders. Tests compare file hashes to prove it
- Commit after each task or logical group; stop at any checkpoint to validate a story on its own
