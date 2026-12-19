# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

LAICA is a local, AI/algorithm-assisted photo culling desktop app (Python 3.12, PySide6). The
governing rules are in `.specify/memory/constitution.md`; feature designs live in `specs/`
(Spec Kit). Features 001 (core culling gallery), 002 (help menu, gesture zoom, quality-of-life actions;
`specs/002-help-zoom-qol/`), 003 (photo groups, comparison grid, grouped export;
`specs/003-photo-groups/`) and 004 (image types and stacks: HDR, composites, brackets, panoramas;
`specs/004-image-type-recognition/`), 005 (face recognition and person search;
`specs/005-face-recognition/`), 006 (suggested rejects and the sharpness mask;
`specs/006-reject-suggestions/`), 007 (subjects and objects; `specs/007-object-recognition/`),
008 (cleanup and polish; `specs/008-cleanup-polish/`), 009 (finish and export;
`specs/009-finish-and-export/`), 010 (image descriptions; `specs/010-image-descriptions/`), 011
(content-aware grouping; `specs/011-content-grouping/`), 012 (subfolders;
`specs/012-subfolders/`), 013 (anonymous mode; `specs/013-anonymous-mode/`), 014 (macOS app;
`specs/014-packaging/`), 015 (duplicates and folder separation; `specs/015-duplicates-and-folders/`),
016 (added folders; `specs/016-added-folders/`) and 017 (rotate, crop, flat export, larger
comparison, duplicates first; `specs/017-crop-rotate-export/`) are implemented.

## Environment and commands

- Virtualenv at `.venv/` (PyCharm interpreter "Python 3.12 (LAICA)"). Use `.venv/bin/python`,
  `.venv/bin/pip`, `.venv/bin/pytest`, `.venv/bin/ruff`, `.venv/bin/mypy`.
- Install: `.venv/bin/pip install -e ".[dev]"`
- Run: `.venv/bin/python -m laica [folder]`
- Checks: `ruff check .`, `mypy` (strict, the whole `laica` package), `pytest` (runs with sockets
  disabled).
- Performance budgets: `pytest tests/perf -m perf` (slow, opt-in).
- `.idea/` holds PyCharm settings. Don't edit it by hand.

## Architecture (src/laica)

- `core/` is pure Python with no Qt: models, scanner (JPG+RAW pairing), metadata (exifread plus
  own CR3/RAF readers), fingerprint (moved-folder matching), zoom, session_store (SQLite WAL in
  the per-user data dir), history (undo/redo) and finalize.
- `imaging/`: previews (embedded RAW preview or paired JPEG, Pillow draft decoding), thumbnail
  cache, prefetch (prioritised `JobScheduler`), decode_pool (spawn process pool for gallery
  thumbnails and metadata; `LAICA_NO_PROCESS_POOL=1` disables it, `LAICA_DECODE_PROCESSES=n` sizes
  it), raw_develop (opt-in full RAW in a subprocess).
- `platform/`: per-user paths and the trash backend.
- `ui/`: main window, gallery model/delegate/view, loupe (large view), finalize dialog, restore
  banner, settings, and the context-routed shortcut registry (`shortcuts.py`).
- **The main window is split into mixins** (feature 008). `ui/main_window.py` (`MainWindow`) keeps
  `__init__`, layout, actions, contexts, settings and events. Each area is a mixin in `ui/window/`:
  - `folder.py`: opening, metadata pass, restore, recent folders, rescans, previews;
  - `groups.py`: groups, correcting, group gallery, right-click menu, comparison, export, sorting;
  - `stacks.py`;
  - `viewer.py`: large view, zoom, full RAW, sharpness mask;
  - `decisions.py`: decisions, filters, auto-advance, Finish;
  - `sidebar.py`;
  - `people.py`;
  - `analysis.py`: suggestions, subjects, background work.

  Shared constants are in `ui/window/common.py`. Methods keep their names (`window.open_loupe()`
  etc.). The mixins inherit `ui/window/base.py` (`WindowBase`), a typing-only base **generated**
  by `python -m tests.tools.window_base`. Re-run it after adding window attributes or methods;
  `tests/unit/test_window_base.py` fails when it is stale.
- Background jobs return `(generation, result)` via `prefetch.tagged(gen, fn, *args)`. Do not use
  default-argument lambdas: mypy cannot type them.
- `core/zoom.py`: the large view's zoom is a float (`ViewerState.scale`, `None` = fit, max 200 %);
  keys step through `ZOOM_STOPS`. `core/navigation.py` (next unmarked; `next_undecided` for
  auto-advance: after Keep / Reject the next photo that is neither kept nor rejected, stars do not
  count), `core/recent.py`.
- `platform/reveal.py`: show a file in Finder / Explorer / the freedesktop file manager.
- `ui/status_items.py`: folder-wide information in the status bar's right side. Each item has a
  detail box (click or key):
  - view and thumbnail size (with the size slider; `Mod+Shift+V`);
  - filters (with the filter chips; `Mod+Shift+K`);
  - background work (`TaskTracker`: running, waiting and done steps; `Mod+Shift+J`);
  - folder (`Mod+Shift+L`);
  - culling progress, as symbols and numbers (`Mod+Shift+I`).

  The view and filter boxes are built once; the others when opened.
- `ui/sidebar.py`: the information sidebar, **photo-only**: group, people, type with subjects,
  histogram (`ui/histogram.py`, from the image in memory, sampled before converting), photo info.
  Each section is a `_SectionArea` with a draggable `_Grip`
  below it (dragged heights in the preference `view.sidebar_layout`, JSON; double-click = natural). Group names are edited in the gallery (`ui/group_name_edit.py`, opened by
  `GalleryList.start_rename` over the band title or header). The status bar carries short `notify()` messages on the left and `StatusPanel` on the right.
- Feature 003: `core/similarity.py` (CPU descriptors: pHash, Lab grid, HSV histogram),
  `core/grouping.py` (`suggest`, `Grouping`, merge/split/move/rename/regroup), `core/export.py`
  (plan → `ExportConfirmation` → execute) with `platform/fs_move.py` (no-clobber, verified moves),
  `ui/compare_view.py` (2×2 comparison, context C; feature 009: a zoom per photo in
  `ComparisonSession.views`, `linked` = Link zoom, key L, preference `compare.link_zoom`),
  `ui/key_hints.py` (bottom-left key panel). Custom shortcuts: `ActionRegistry.rebind` /
  `overrides` / `apply_overrides`, stored in the preference `keys.custom`; the contract tests check
  the defaults. The group gallery (G) is a mode of `GalleryList`
  (`group_rows`: painted headers). The gallery always places items itself (`gallery_view.flow_slots` in `doItemsLayout`): each cell is as wide as its photo (portrait ones are narrower, from the metadata), every cell in a line gets the same extra space, full lines fill the width. Catalog
  schema v2 adds `photo_group`, `group_member`, `item_descriptor`, `export_log`. Grouping edits and
  decisions share one undo history; group writes go through `MainWindow._persist_queue` (ordered,
  off the GUI thread).
- Feature 004: `core/makernotes.py` (own EXIF / maker-note reader → `ShotInfo`, read in the
  metadata pass; the single place for maker knowledge, `contracts/type-markings.md`),
  `core/imagetypes.py` (`classify`, badge labels, stack names), `core/stacks.py` (`recognise`:
  camera brackets, a multiple exposure with its sources, suggested panoramas and unmarked
  brackets; edits returning `StackChange`), `core/panorama.py` (phase-correlation shift). The
  panorama shifts come from `decode_pool.panorama_pair_task` after the descriptors. Catalog
  schema v3 adds `item_shot`, `stack`, `stack_member`, `stack_dismissed`, `pano_pair`. A closed
  stack is one tile: `GalleryFilterProxy` hides its other frames (`GalleryModel.is_hidden_frame`);
  decisions on it are expanded to all frames (`MainWindow.expand_closed_stacks`). Grouping treats
  a stack as a unit (`suggest(..., stacks=)`). Stack edits share the undo history.
  `testdata/` (not committed) holds the user's Fujifilm samples; `testdata/mixed` is the
  reference set (`tests/helpers/sample_reference.py`, opt-in tests marked `samples`,
  `python -m tests.tools.stack_report testdata/mixed --expect mixed`).
- Feature 005: `imaging/face_models.py` (YuNet + SFace through OpenCV, bundled in
  `src/laica/models/`, SHA-256 checked), `decode_pool.face_batch_task`, `core/faces.py` (clusters by
  average linkage, suggestions, examples, edits returning `PeopleChange`, `PersonFilter`),
  `core/people_store.py` (a separate `people.sqlite3` next to the catalog: `secure_delete`, WAL
  truncation, "clear all" rewrites the file with `VACUUM` — never removes it), `ui/people.py`
  (`PeopleController`: analysis after the descriptors, only with consent; recompute off the GUI
  thread above 500 faces), `ui/people_section.py` (sidebar, context P), `ui/person_library.py`
  (context B), `ui/person_find.py`, `ui/face_consent.py`, `ui/people_board.py` (the People window: "This folder",
  context S, and "All folders" = the person library, context B; tile keys `face:<id>` for single
  faces; `FacesView` sorts faces by `faces.by_similarity`; `PeopleController.move_faces_to` moves
  faces to another person; `ui/person_library.py` only keeps the old name). `faces.EXAMPLES_STORE_ALL` (temporary, calibration):
  all named faces are stored as examples, recognition uses `EXAMPLES_MAX` (`PeopleController.matching`). Licences of every component:
  `src/laica/licenses/` + `tests/unit/test_licenses.py`. UI tests store synthetic faces
  (`tests/helpers/face_vectors.py`) before opening a folder; window fixtures answer the consent
  with `_consent_override`.
- Feature 006: `core/quality.py` (measurements from a greyscale preview: exposure stats, 12 × 8
  sharpness map by **edge acuity** — fine ÷ coarse slope at clear edges, bokeh / highlights ignored,
  grain-adaptive; per-pixel `sharpness_mask`; `R_SHARP` calibrated on the user's samples),
  `core/rejects.py` (reasons, levels, section membership and order, weaker near-duplicates; pure),
  `decode_pool.quality_batch_task` / `sharpness_mask_task`, `ui/rejects.py` (`RejectsController`:
  measure after the descriptors, derive on every change). Catalog schema v4 adds `item_quality`,
  `suggestion_state`, `photo_group.dup_check`. "Suggested to remove" is a **view**: the gallery
  model moves section keys after the last group (`GalleryModel.set_section`, headings are
  `GroupInfo` ids `rejects:<REASON>`); group membership never changes, so a photo taken back is
  in its group again. Answers are `SuggestionChange`s (marks + states, one undo step); `set_mark`
  routes through `RejectsController.mark_change`. UI tests run with `rejects.level = off` unless a
  test stores measurements (`tests/ui/test_rejects.py`).
- Feature 007: `imaging/subject_models.py` (YOLOX-tiny objects + U²-Net-p saliency through OpenCV
  DNN, bundled in `src/laica/models/`, SHA-256 checked, 2 DNN threads), `core/subjects.py` (pure:
  object limits, main-subject choice from the saliency map, pack / unpack, presence tokens
  `obj:<name>`, grouping sign / similarity), `decode_pool.subject_batch_task` / `subject_focus_task`,
  `ui/subjects.py` (`SubjectsController`: analysis after the quality pass;
  `subjects.enabled` off = everything as before). Faces, quality, subjects and their focus checks
  run in **one low-priority analysis process** (`decode_pool.analysis_pool`, scheduler lane
  `"analysis"`, one job at a time); the subject models use the **GPU via ONNX Runtime**
  (`imaging/accelerator.py`: Core ML / DirectML / CUDA, preference `ai.accelerator`, CPU fallback;
  `LAICA_NO_GPU=1` disables it). Order in that lane: faces → subjects → quality; "Blurred" /
  "Subject out of focus" wait for a photo's subject. Background jobs yield to the large view
  (`JobScheduler(yield_to=...)`). Catalog schema v5 adds
  `item_subjects`, `subject_focus`. Rule 6b in `core/rejects.py` (no face seen → the main subject,
  confirmed by `quality.subject_focus`; a sharp subject vetoes "Blurred"); rule 4b in
  `core/grouping.py` (`suggest(..., subjects=)`, only for days whose photos all have results).
  Objects join the person filter (`MainWindow._present_of`) and the find dialog; the frames key
  draws subject outline and object frames. UI tests run with `subjects.enabled = false` unless a
  test stores results (`tests/ui/test_subjects.py`); `tests/tools/subject_report.py` calibrates
  (testdata only).
- Feature 009: **Finish** replaces Finalize and Export. `core/finish.py` (`FinishScope` whole folder
  or one group incl. closed-stack frames, `plan_finish`, `FinishConfirmation`, `execute`: export
  first, then the Trash; it only calls `export.execute` / `finalize.execute`). `plan_export(...,
  only=, prefix=)` names files `<date>_<number>_<name>` (one running number per export folder,
  continuing after `highest_number(target)`); `plan_removal(..., only=)`. `ui/finish_dialog.py`
  (context F) hosts `ui/export_panel.py` and `ui/removal_panel.py`; the window's `open_finish` /
  `finish_dialog` / `_on_finished` (decisions.py) and `finish_group` (groups.py, Mod+Shift+Enter,
  only when every photo of the group is decided). Context E is retired. `ui/settings_dialog.py`
  is in pages (`PAGES`); simple switches go through `_switch` and the window's `apply_setting(key)`
  applies a changed preference at once. Preferences
  `finish.prefix`, `finish.export_on`, `finish.trash_on`.
- Feature 010: `imaging/clip_model.py` (OpenCLIP ViT-B/32, 8-bit, image + text vectors) and
  `imaging/caption_model.py` (Florence-2-base int8, 512 px, greedy decoding) behind
  `imaging/description_models.py`; pure tokenisers `core/clip_tokens.py`, `core/caption_tokens.py`.
  **The large ONNX files are not in git** (`.gitignore`; made by `tests/tools/export_clip.py` /
  `fetch_florence2.py`, SHA-256 checked, feature off without them). Missing ones are offered for
  download at start-up (`imaging/model_download.py`: `SOURCES` = GitHub release `models-v1` for
  CLIP, Hugging Face pinned revision for Florence-2; verified in memory, written to
  `app_data_dir()/models`, which `clip_model.model_path` prefers; `ui/model_download.py`: dialog,
  thread, preference `descriptions.download_ask`). Only after the user agrees (constitution I);
  tests replace the opener. `decode_pool.description_batch_task`
  runs last in the analysis lane (after quality); `ui/descriptions.py` (`DescriptionsController`:
  cache, queue, selected photo first, searches; **two passes** (feature 011): first the CLIP vectors
  of all photos (`part="vector"`, `VECTOR_BATCH` photos per thread, rows with `VECTOR_MODEL_ID`,
  `DescriptionIndex.captioned` false), then the sentences (`part="caption"`), which complete the rows
  with `MODEL_ID`; grouping, search and similar photos need only the first. One background job at a time, sized when sent: 1
  thread while the user is active, `idle_workers()` = 80 % of the cores, capped at half the available memory (`platform/memory.py`, 200 MB per photo) (one photo per core, threads
  in the analysis process) after `IDLE_AFTER_S` without input — `ActionRegistry.on_input` sees
  keys, clicks and scrolling on the attached native windows) over `core/descriptions.DescriptionIndex`;
  `core/text_search.py` (score minus the neutral prompt "a photo", similar photos); content names
  (`Grouping.content_names`, set in `show_grouping`; `display_name` = user name → content → time).
  Catalog schema v6 adds `item_description` (v7: `detail`, the `<DETAILED_CAPTION>` shown in the sidebar; the short caption names groups). Content names are unique per folder (distinguishing word → time → number). A search is a proxy filter (`set_text_matches`, match
  order, no group bands); Escape clears it. UI tests run with `descriptions.enabled = false` unless a
  test stores results (`tests/ui/test_text_search.py` stubs job submission; the models never run
  there); model tests are marked `models` and skip without the files.
- Feature 011: rule 4c in `core/grouping.py` (`GROUPING_VERSION` 5): `suggest(..., content=)` takes
  the content vectors (window: `content_vectors()` in `ui/window/groups.py`, None while describing
  is off); a day uses them only when all its photos are described (like rule 4b). Same scene
  (`C_SAME`, `C_ANCHOR`, `S_CONTENT_LOOK`) joins, a clear change (`C_CHANGE`) splits except a
  look-alike burst; `C_KEEP` (off) would let strong content veto a 4b subject change.
  `DescriptionsController` calls `request_regroup` when a day becomes fully described.
  `tests/tools/grouping_report.py --content [--sweep] [--describe-cache FILE]` calibrates;
  calibration shoots are private and named only "private shoot C" etc. in the repo.
- Feature 012 (subfolders): `core/scanner.scan_tree` walks the folder and its subfolders (depth
  first, natural order; hidden, linked and system folders skipped; `limit` for the large-tree
  question, `LARGE_TREE` in `ui/window/folder.py`). **Keys and file names are relative POSIX
  paths** (`b/c/img_1`, `B/C/IMG_1.JPG`), so `folder / f.name` works everywhere and the folder's own
  photos keep their keys; `Item.subfolder`. Pure helpers in `core/folders.py` (`folder_order_key`,
  `folder_labels`, `heading_name`, `Scope`, `FolderBoundaryError`). Order is folder first
  (`sort_items`, `Grouping.sort_key`, export numbering); rule 0 in `core/grouping.py`
  (`GROUPING_VERSION` 6) partitions by (subfolder, day); stacks are recognised per folder; group,
  merge, move and stack edits across folders raise `FolderBoundaryError` (the window shows the
  message). LAICA's own group names start with the folder label and " - " (`Grouping.folder_label`,
  `FOLDER_NAME_SEP`; also with folder separation off, then the first photo's folder; preference
  `groups.folder_names`, set on the grouping in `show_grouping`; user names never); the export stays
  flat (bare file names). `flow_slots(folders=)` starts a new line
  per folder and `GalleryList` paints a `FolderHeader` above it (gallery and group gallery; none
  for a flat folder or a search). `SessionStore.open(scope=)`: with `Scope.TOP` (preference
  `folders.subfolders` off, or "Only this folder") subfolder rows are not loaded, not missing, not
  pruned. The watcher polls every scanned directory. `folder.next` / `folder.prev`
  (`folder_step` in `ui/window/decisions.py`).
- Feature 013 (anonymous mode): an **anonymous dataset** is one SQLite file chosen by the user
  (`core/anonymous.py`: identity in `dataset_meta`, `create_dataset`, `read_identity`,
  `set_folder` re-keys a moved folder, `delete_dataset`). It holds the catalog schema
  (`SessionStore(path, anonymous=True, settings_from=general)`: rollback journal, `secure_delete`;
  settings read from the general store as starting values, never `FOLDER_SETTINGS`) and the people
  tables (`PeopleStore(path, embedded=True)`). The window keeps `general_store` / `general_people`
  and `_switch_stores` (in `ui/window/folder.py`) swaps `self.store`, `self.people.store` and
  `thumb_cache_dir = "dataset:<path>"` (workers keep thumbnails in the dataset's `dataset_thumb` table,
one short connection per call, `imaging/thumbnail_cache.DatasetThumbCache`); every controller reads
  `window.store` at call time, so features need no anonymous code. Guards: no recent folders, no
  moved-folder restore. **Any new writer to LAICA's data or cache folders must go through
  `self.store` or be listed in `specs/013-anonymous-mode/contracts/trace-guarantees.md`;
  `tests/ui/test_anonymous_mode.py` snapshots both folders byte for byte.** Dialogs for datasets
  use Qt's own dialog (`pick_path`, `_pick_override` in tests).
- Feature 014 (packaging): `packaging/` holds the PyInstaller recipe (`laica.spec`: all `laica`
  resources except the large CLIP / Florence-2 files, which are downloaded on first start; bundle
  id `app.laica.LAICA`, no personal names), `launcher.py` (`freeze_support()` first) and
  `build_macos.sh` (app + dmg; runs the app's `--self-check`). `laica.selfcheck` loads every bundled
  resource through the app's own loaders, plus a worker process (`laica --self-check`, also
  `--version`). The version lives only in `laica.__version__` (pyproject reads it). Workers watch
  their parent (`decode_pool._watch_parent`) and exit when LAICA dies. CI: `.github/workflows/
  package-macos.yml` (tags `v*` = `__version__`, manual runs). A new runtime data file or native
  dependency must still pass `packaging/build_macos.sh`.
- Feature 015: **folder separation** per folder (`FolderSession.folder_sections`, additive column;
  `view.folder_sections`, Mod+Shift+E, `toggle_folder_sections` in `ui/window/groups.py`). A
  `by_folder` flag goes to `suggest` / `Grouping` (off: every photo in folder "", no labels, no
  boundary errors; on: user groups spanning folders are split), `stacks.recognise` / `create`,
  `sort_items`, `content_names(per_folder=)`, export numbering, and `GalleryList.folder_sections`
  (no headings). **Exact duplicates**: `core/duplicates.py` (candidates from equal file sizes and
  the descriptors' colour grids turned back to the stored orientation, `GRID_BITS` / `GRID_DIFF`;
  `duplicate_sets`; `copies` with `original_order`), `decode_pool.content_hash_task` (SHA-256 of
  JPEG pixels / RAW sensor data), additive table `item_content`, `ui/duplicates.py`
  (`DuplicatesController`, after the descriptors, analysis priority) → `RejectsController.copy_of`
  → `Reason.COPY` ("Duplicate", first heading). Additive storage keeps `SCHEMA_VERSION` 7 so older
  LAICA versions still open the catalog read-write.
- Feature 016 (added folders): `session_root` (additive) lists folders added to a session
  (`SessionStore.load_roots` / `add_root` / `remove_root`). `scanner.scan_added` gives their photos
  **absolute** keys and file names (`folders.is_added`, `root_key`), so `folder / f.name` still
  works; `Item.subfolder` is then an absolute directory, sorted after the opened tree
  (`folder_order_key`) and titled by `MainWindow.folder_title`. `window/folder.scan_session` scans
  the main folder plus the available added ones; `SessionStore.open(roots=)` leaves photos of
  removed or unavailable added folders untouched (`in_scope`). `FolderSession.roots` also feeds the
  export-target check. Actions `file.add_folder` / `file.remove_folder`; `reload_session` reopens in
  the same mode (normal / anonymous).
- Feature 017: **photo edits** (`PhotoEdit`: quarter turns on top of the EXIF orientation + an
  optional `CropRect` in fractions of the turned picture; `Item.edit`) live in the additive table
  `item_edit` (`SessionStore.load_edits` / `save_edits`, loaded by `open`), change through
  `EditChange` in the undo history (`apply_edits`, `write_edits` queued). Geometry is pure in
  `core/edits.py` (`display_size`, `map_box`, `affine`, `stored_crop` for the sidecar,
  `constrain`). Views draw through `ui/edit_view.py` (`edited_image`, `map_rect`,
  `overlay_transform`): tiles (`gallery_delegate`, widths from `display_size`), loupe
  (`full_size`, `shown_image`, every overlay), comparison. Previews / thumbnails / analyses stay
  unedited. The crop tool is `ui/crop_tool.CropSession`, a mode of the loupe (`loupe.crop`,
  context **K**, exclusive in `active_contexts`; `start_crop` … in `ui/window/viewer.py`). Export
  extras: `plan_export` plans `ExportExtra`s (`_crop.jpg` from the JPEG, `<RAW>.xmp`) for cropped photos;
  `execute(render=)` writes them after a successful move (`fs_move.write_new`: part file +
  no-clobber; `core/xmp_sidecar.py`); the window's `render_crop` runs
  `imaging/crop_render.crop_jpeg_task` in the decode pool (from the JPEG; RAW-only photos get the
  sidecar only — no RAW development, user decision). `plan_export(flat=True)` (preference `finish.flat`, Alt+F) = one folder "".
  The comparison's page size is `ComparisonSession.per_page` (`GRID_SIZES`, `grid_layout`,
  preference `compare.grid`). **Duplicates first**: `DuplicatesController.done` (descriptors
  done + candidates checked + nothing hashing) gates `AnalysisMixin.start_analyses()`; every
  analysis `todo` skips `analysis_excluded()` (copies whose COPY suggestion is not taken back,
  empty when the reason is off); `exclusions_changed()` restarts them.
- Idle use of the decode processes: low-priority jobs (off-screen thumbnails, descriptors,
  panoramas, duplicate hashes) run `BACKGROUND_ACTIVE` (2) at a time while the user works and all
  but one decode process while idle (`AnalysisMixin.apply_idle_limits`, polled with the task
  status; `note_input` drops back at once; `JobScheduler.set_background_limit`). The analysis
  lane (faces, subjects, quality and their focus checks) runs one job at a time while the user
  works and up to `analysis_processes()` (cores ÷ 3, 1–4) while idle, capped by half of
  `memory.available_bytes()` (which counts caches the system would free) at
  `ANALYSIS_PROCESS_BYTES` (1.4 GB, measured) each; the pool starts processes only as needed and
  `DecodePool.shrink` lets them go once the user is back and none has a job. Subjects on the GPU
  get a lane of their own (`set_group`, one at a time: two processes on one GPU were slower).
  Descriptions have their own single process (`describe_pool`), so their models load once.
- `ui/shortcut_reference.py` (searchable list), `ui/help_content.py` + `ui/help_dialogs.py`
  (Quick Start, About), `ui/toast.py`, `ui/gc_guard.py`.
- Layering: `ui → imaging/core/platform`, `imaging → core`; `core` never imports Qt or `ui`.

## Rules that are easy to break

- Tests that open "another, empty folder" must not use a parent of a test shoot: since feature 012
  a parent lists its subfolders' photos.
- Only `core/finalize.py` and `core/export.py` (through `platform/fs_move.py`, which only
  `export.py` may import; feature 017: `fs_move.write_new` removes only the export's own part
  file in the target) may remove or move files (ruff `banned-api`, plus
  `tests/unit/test_removal_isolation.py`). Exceptions for LAICA's own files only:
  `imaging/thumbnail_cache.py` (its cache folder), `core/anonymous.py` (files identified as
  anonymous datasets) and `platform/app_files.py` (the reset: only the names LAICA creates in its
  data and cache folders, after the typed word "confirm"); user decisions 2026-12-18. A new file
  LAICA writes to its folders must be added to `app_files._DATA` / `_CACHE` (Settings ▸ Storage). Never write into the user's photo folders; the export
  writes only into the target the user confirmed.
- Every user action needs a shortcut registered in `ui/shortcuts.py`'s registry (one meaning per
  context; contexts G, L, C comparison, F Finish, R restore). `tests/ui/test_shortcut_contract.py`
  mirrors the features' `contracts/keyboard-shortcuts.md`. The Quick Start text refers to keys as `{key:<action id>}`.
- The registry filters key presses on the native windows of the main window and its modal
  dialogs (`ActionRegistry.attach`), never app-wide (an app-wide Python event filter crashed
  PySide now and then), and never while a text field has focus. UI tests must send keys with
  `tests/ui/conftest.py::press` / `send_key` (to the native window), not `qtbot.keyClick(widget)`.
- Garbage collection runs on the GUI thread only (`ui/gc_guard.py`, installed in `create_app`);
  collecting on worker threads crashed PySide now and then.
- User feedback goes through `MainWindow.notify()` (status bar, or a toast while it is hidden).
- Finish (feature 009) needs the confirmation tick box; a part with nothing in it is skipped. With
  both parts empty it says "Nothing to do". Exported names never change files in the shoot folder.
- The active context counts only modal dialogs owned by this window (`MainWindow._owns`).
- Similarity descriptors are computed only after `metadata_settled`, in `decode_pool`
  (`descriptor_batch_task`, `Priority.ANALYSIS`), and cached in the catalog by file signature.
- Exposure data for the sidebar is read on demand (`decode_pool.exposure_task`), never during
  a folder load (in the gallery only after `metadata_settled`, debounced) (perf P4).
- Worker results reach the GUI through `GuiBridge` (time-boxed draining). Never block the GUI
  thread with I/O or decoding.
- Per-item Python work during a folder load (parsing, decoding, image conversion) belongs in
  `decode_pool` tasks, not on threads: it competes with the GUI thread for the GIL (perf P4).
  PySide C++ calls keep the GIL too, so a slow Qt call on a thread still stalls the GUI.
- Tests generate synthetic RAW fixtures (`tests/helpers/raw_fixtures.py`); there are no binary
  fixtures in the repo.
