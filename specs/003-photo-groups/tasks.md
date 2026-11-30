---

description: "Task list for feature 003: photo groups, comparison grid, grouped export, filters"
---

# Tasks: Photo Groups, Best-of-Group Comparison and Grouped Export

**Input**: Design documents from `/specs/003-photo-groups/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md),
[data-model.md](data-model.md), [contracts/](contracts/), [quickstart.md](quickstart.md)

**Tests**: Included. The project works test-first (features 001 and 002), the constitution
requires tests for stack detection and the removal path, and quickstart.md names the test files.
Write each story's tests first and see them fail.

**Organization**: Tasks are grouped by user story. Stories run in the plan's order: US1 → US2 →
US6 → US3 → US4 → US5 (US6 is small and supports the export warning flow).

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: User story from spec.md (US1–US6)
- Paths are relative to the repository root (single project, `src/laica`, `tests`)

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Baseline and dependencies

- [X] T001 Run `ruff check .`, `mypy src/laica/core` and `pytest` on branch `003-photo-groups` and record the baseline counts (348 passed, 1 skipped expected) in a new specs/003-photo-groups/checklists/validation.md
- [X] T002 [P] Declare `numpy>=2` explicitly in the `dependencies` of pyproject.toml (already installed via rawpy; research G1) and reinstall with `.venv/bin/pip install -e ".[dev]"`
- [X] T003 [P] Create the synthetic scene generator in tests/helpers/scenes.py: `burst(n, seed, shift_px, noise)`, `scene(kind, seed)` for clearly different subjects, `pan(n, step)` for a slow pan over a gradient, each returning PIL images, plus `write_series(folder, specs)` that writes JPGs (and optional RAW fixtures via tests/helpers/raw_fixtures.py) with capture times and sub-seconds from the spec (research G1, contracts/grouping-rules.md test obligations)

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Models, catalog schema v2, the shared undo history and the new shortcut context that
every story uses.

**⚠️ CRITICAL**: No user story work can begin until this phase is complete.

- [X] T004 [P] Write tests in tests/unit/test_store_migration_v2.py: a version-1 catalog (created with the v1 DDL) opens, is upgraded to `user_version` 2 with the new tables `photo_group`, `group_member`, `item_descriptor`, `export_log`, and keeps all items, marks and ratings; a version-3 catalog still opens read-only; groups, descriptors and export-log rows round-trip and are deleted with their folder (ON DELETE CASCADE)
- [X] T005 [P] Write tests in tests/unit/test_history_grouping.py: a `GroupingChange` (data-model.md GroupingChange.before, GroupingChange.after, GroupingChange.label) undoes and redoes in one shared history with `DecisionChange`s in user order; undo writes through to the store; the history cap applies to both kinds
- [X] T006 Add `GroupOrigin` (SUGGESTED, USER), the frozen `Group` dataclass with `id`, `folder`, `name`, `origin`, `members`, `day` and the derived `start_time`, `is_single` (data-model.md Group.id, Group.name, Group.origin, Group.members, Group.day), `GroupingChange`, and the `SETTING_DEFAULTS` keys `view.groups`, `compare.min_rating`, `export.last_target_parent` (data-model.md Preferences) to src/laica/core/models.py; validate `Group.name` per data-model.md Group.name in a `validate_group_name()` helper
- [X] T007 Bump `SCHEMA_VERSION` to 2 in src/laica/core/session_store.py and add the DDL for `photo_group` (id, folder_path FK, name, origin CHECK, created_at, updated_at), `group_member` (folder_path, base_key, group_id; PK folder_path+base_key; FKs to item and photo_group with ON DELETE CASCADE), `item_descriptor` (folder_path, base_key, signature, version, phash INTEGER, grid BLOB, hist BLOB) and `export_log` (folder_path, base_key, target_path, group_name, mark, rating, exported_at); add store methods `load_groups`, `save_groups(folder, groups, removed_ids)` (one transaction), `load_descriptors`, `save_descriptors`, `append_export_log` (data-model.md Group, Descriptor, ExportLog)
- [X] T008 Generalise `DecisionHistory` in src/laica/core/history.py to a union `Change = DecisionChange | GroupingChange`: `apply_grouping(change)`, undo/redo dispatch per kind, store write-through via `save_groups`, and a `on_grouping_change` callback beside `on_change` (research G6)
- [X] T009 Add the shortcut context `C` ("Comparison") to `ALL_CONTEXTS` and `CONTEXT_TITLES` and the key name `F2` (label "F2") to the chord normaliser in src/laica/ui/shortcuts.py; extend the context resolver in src/laica/ui/main_window.py so the comparison page reports `C` (contracts/keyboard-shortcuts.md Rules)

**Checkpoint**: schema v2, models and shared history in place; existing tests still pass.

---

## Phase 3: User Story 1 - See my shoot as series instead of a flat list (Priority: P1) 🎯 MVP

**Goal**: LAICA suggests groups (time first, then refined by look) and shows them as faint bands
with a name pill, without disturbing browsing.

**Independent Test**: Open the `--groups` sample folder; groups match `groups.json`, days never
mix, the selection never jumps, Alt+Down/Up walk groups, keys and marks work as before.

### Tests for User Story 1 ⚠️

- [X] T010 [P] [US1] Write tests in tests/unit/test_similarity.py: `compute_descriptor` is deterministic, applies orientation, and produces the field sizes of data-model.md Descriptor.phash, Descriptor.grid, Descriptor.hist; `similarity` is symmetric, equals 1 for identical photos, is ≥ `S_BURST` for burst frames from tests/helpers/scenes.py, and < `S_ANCHOR` for different scenes; descriptor serialisation round-trips
- [X] T011 [P] [US1] Write tests in tests/unit/test_grouping.py covering every rule and test obligation of contracts/grouping-rules.md: time-only stage, refined stage, `HARD_GAP`, day boundary (data-model.md Group.day), anchor stops a slow pan from chaining, missing descriptors, USER groups are hard boundaries and never receive new items (data-model.md Group.origin), stable ids for unchanged SUGGESTED groups, determinism, gallery order (data-model.md Grouping invariants), and suggested names per data-model.md Group (`suggested_name`)
- [X] T012 [P] [US1] Write tests in tests/ui/test_groups.py: after opening a `write_series` folder the model reports the expected groups via `GroupRole`; no descriptor task is queued before `metadata_settled` (perf P4); the selection key is unchanged when groups are applied; `group.next` / `group.prev` (Alt+Down/Up) move to group starts in G and L; `view.groups` (G) toggles the plain gallery and is remembered; sorting by file name hides groups; the sidebar shows the group name and "Photo n of m"
- [X] T013 [P] [US1] Add the contract rows `group.next`, `group.prev`, `view.groups` to tests/ui/test_shortcut_contract.py and a test that `Alt+Down` and `F2` normalise to the expected chords

### Implementation for User Story 1

- [X] T014 [P] [US1] Implement src/laica/core/similarity.py: `DESCRIPTOR_VERSION`, `Descriptor` (data-model.md Descriptor.phash, Descriptor.grid, Descriptor.hist, Descriptor.version), `compute_descriptor(img: PIL.Image)` (32×32 luminance DCT hash, 8×8 Lab means, HSV 8×4×4 histogram with NumPy), `similarity(a, b)` with the weights of contracts/grouping-rules.md, and `to_bytes` / `from_bytes`
- [X] T015 [US1] Implement src/laica/core/grouping.py: constants of contracts/grouping-rules.md, `GROUPING_VERSION`, `Grouping` (groups + `item → group` map, invariants of data-model.md Grouping), `suggest(items, descriptors, keep)` with the time-only and refined rules, `ordered_items()` (groups by start time, members by capture time), `suggested_name(group, index_in_day)` and `display_name` (data-model.md Group.name); pure, no Qt
- [X] T016 [US1] Add `descriptor_batch_task(items, folder, cache_dir)` to src/laica/imaging/decode_pool.py: load the cached 512 px thumbnail (generate it if missing), apply orientation, compute descriptors, return `(key, signature, bytes)` per item, never raise per item (unreadable → no descriptor); add `Priority.ANALYSIS` below all thumbnail priorities in src/laica/imaging/prefetch.py (research G3, G4)
- [X] T017 [US1] Add `GroupRole` (tint 0/1/None, first-in-group, last-in-group, day start date, display name) and group-aware ordering to src/laica/ui/gallery_model.py (`GalleryModel.set_grouping(grouping)` reorders by `Grouping.ordered_items()` when grouping is on and sorting is by capture time; plain order otherwise)
- [X] T018 [US1] Paint group bands, the name pill (top-right of a group's first photo, elided) and the day mark (date in the pill, 2 px accent on the left edge) in src/laica/ui/gallery_delegate.py; add `GROUP_TINT_A`, `GROUP_TINT_B` to src/laica/ui/theme.py; bands join across neighbouring cells of one group and are rounded at its ends; singles have no band (research G7)
- [X] T019 [US1] Wire background grouping in src/laica/ui/main_window.py: load stored groups and descriptors on folder open (SC-003); after `metadata_settled` apply the time-only grouping; queue descriptor batches of 32 for items without a valid descriptor (data-model.md Descriptor.signature, Descriptor.version); on each finished day run `suggest` in a worker thread, apply on the GUI thread preserving the current key, persist SUGGESTED groups; re-run for new/missing items after a rescan; cancel on folder change (research G3)
- [X] T020 [US1] Register `group.next`, `group.prev`, `view.groups` (contracts/keyboard-shortcuts.md) in src/laica/ui/main_window.py with a new **Group** menu and the View ▸ Show Groups entry
- [X] T021 [US1] Add a "Group" section to src/laica/ui/sidebar.py (display name, "Photo n of m", kept/rejected counts in the group; FR-038) and feed it from `MainWindow.update_photo_info`

**Checkpoint**: grouped gallery works read-only; MVP deliverable.

---

## Phase 4: User Story 2 - Correct the grouping (Priority: P1)

**Goal**: Merge, split, move (keys and drag and drop), regroup; undoable and persisted.

**Independent Test**: Merge, split, drag, move by key, undo, reopen — result matches each step.

### Tests for User Story 2 ⚠️

- [X] T022 [P] [US2] Extend tests/unit/test_grouping.py with the transitions of data-model.md Group (merge keeps the earlier id and name rule of Group.name, split gives the second part a new id and `name=None`, move deletes emptied groups, every touched group becomes USER per Group.origin, regroup_all) and their `GroupingChange` inverses
- [X] T023 [P] [US2] Write tests in tests/ui/test_groups.py (extend): M, Shift+M, S (no-op with message on a group's first photo), Alt+Right/Left move the selection, Mod+Shift+G asks for confirmation and regroups, Mod+Z/Mod+Shift+Z undo/redo each, everything survives closing and reopening the window on the same store, read-only catalog blocks edits with a message
- [X] T024 [P] [US2] Write tests in tests/ui/test_group_dnd.py with synthesised `QDragMoveEvent`/`QDropEvent` on the gallery viewport: drop on a photo joins its group; drop at a group boundary creates a new group; drop on the own group changes nothing; dropping external file URLs still opens a folder (contracts/pointer-input.md)
- [X] T025 [P] [US2] Add the contract rows `group.merge_next`, `group.merge_prev`, `group.split`, `group.move_next`, `group.move_prev`, `group.regroup` to tests/ui/test_shortcut_contract.py

### Implementation for User Story 2

- [X] T026 [US2] Implement `merge`, `split`, `move`, `rename`, `regroup_all` returning `(new Grouping, GroupingChange)` in src/laica/core/grouping.py per data-model.md Group transitions
- [X] T027 [US2] Add `MainWindow.apply_grouping_change()` in src/laica/ui/main_window.py (through `DecisionHistory.apply_grouping`, refresh model order, keep current key and selection, update sidebar) and register the actions of T025 with Group-menu entries; `group.regroup` shows a confirmation dialog
- [X] T028 [US2] Enable internal drag and drop in src/laica/ui/gallery_view.py: drag the selected keys (custom MIME type), compute the target (photo vs boundary, research G8) in `dragMoveEvent`, expose the indicator state to the delegate, emit `group_drop_requested(keys, target)`; keep external folder drops working
- [X] T029 [US2] Paint the drop indicator (brightened target band or vertical accent line for "new group here") in src/laica/ui/gallery_delegate.py and connect `group_drop_requested` to `apply_grouping_change` in src/laica/ui/main_window.py

**Checkpoint**: US1 + US2 give a trustworthy, editable grouping.

---

## Phase 5: User Story 6 - Filter the gallery by decision and stars (Priority: P2)

**Goal**: Unrated filter and clickable filter chips in the sidebar.

**Independent Test**: Apply each filter by key and click; correct photos; chips highlight; Esc clears.

### Tests for User Story 6 ⚠️

- [X] T030 [P] [US6] Write tests in tests/ui/test_filters_unrated.py: Mod+4 shows only unrated photos; Shift+3 clears it and vice versa (data-model.md Filter state `unrated_only`); combines with a mark filter; clicking each sidebar chip applies the same filter and highlights it; Esc / the Clear chip removes all; groups with no shown photo are hidden (FR-041)
- [X] T031 [P] [US6] Add the contract row `filter.unrated` (Mod+4) to tests/ui/test_shortcut_contract.py

### Implementation for User Story 6

- [X] T032 [US6] Add `unrated_only` with mutual exclusion against `min_rating` (data-model.md Filter state) to `GalleryFilterProxy` in src/laica/ui/gallery_model.py; register `filter.unrated` in src/laica/ui/main_window.py and include it in `update_filter_label`
- [X] T033 [US6] Make the Filter section of src/laica/ui/sidebar.py always visible with flat, non-focusable chips (Kept, Rejected, Unmarked, Unrated, ★1–★5, Clear) that trigger the registered actions and show the active state (research G14)

**Checkpoint**: filters ready for the export's "show unmarked" step.

---

## Phase 6: User Story 3 - Pick the best photos of a group in a comparison grid (Priority: P2)

**Goal**: 2×2 comparison with sliding, synchronised zoom, remove = reject, full keyboard control.

**Independent Test**: Rate 6 of 8 photos 3★, compare, remove until 2 remain; grid always shows
only remaining candidates, removed ones are rejected, undo restores in place.

### Tests for User Story 3 ⚠️

- [X] T034 [P] [US3] Write tests in tests/ui/test_compare.py: candidate selection (selection > stars ≥ threshold > kept > all; data-model.md ComparisonSession.source, ComparisonSession.threshold); counter "1–4 of 6"; PageDown/Up, arrows crossing rows and Home/End move `first`/`focus` per data-model.md ComparisonSession.first, ComparisonSession.focus; X rejects the focused photo, refills without a gap and keeps order (data-model.md ComparisonSession.candidates); Mod+Z restores it at its place; layout 2×2 / 1×2 / 1×1 by remaining count; P, U, 1–5, 0 act on the focused photo; Shift+1–5 / Shift+0 rebuild candidates; Enter marks all remaining candidates kept in one undoable step (non-candidates untouched) and returns to the gallery, Esc returns without marking, both on the focused photo (spec clarification, FR-023); no candidates → explanation
- [X] T035 [P] [US3] Write tests in tests/ui/test_compare.py (pointer part): wheel slides at fit and when zoomed; Mod+wheel and pinch zoom all tiles to the same relative point (data-model.md ComparisonSession.view); swipe pans when zoomed and slides at fit; click focuses; double-click toggles fit ↔ 100 % (contracts/pointer-input.md)
- [X] T036 [P] [US3] Add all `compare.*` contract rows and `edit.undo`/`edit.redo` in context C to tests/ui/test_shortcut_contract.py

### Implementation for User Story 3

- [X] T037 [US3] Implement `ComparisonSession` (data-model.md ComparisonSession, all fields and the layout rule) as a Qt-free class in src/laica/ui/compare_view.py with candidate building, sliding, focus moves and removal bookkeeping
- [X] T038 [US3] Implement `CompareTile` and `CompareView` (stack page) in src/laica/ui/compare_view.py: paints screen previews like the loupe, shared `ViewerState` via src/laica/core/zoom.py clamped per tile, focus frame, counter, mark/rating badges, input per contracts/pointer-input.md, smooth repaint after gestures as the loupe does
- [X] T039 [US3] Wire the comparison in src/laica/ui/main_window.py: register `compare.open` (C, G/L) and the `compare.*` actions in context C, extend `edit.undo`/`edit.redo` to C, feed tiles from `screen_cache` with prefetch of the next page through `PreviewScheduler`, route X to the existing reject path (spec clarification Q1), remember `compare.min_rating` (data-model.md Preferences), `compare.finish` (Enter) keeps the remaining candidates as one `DecisionChange` and `compare.close` (Esc) returns without marking

**Checkpoint**: choosing the best frame works end to end.

---

## Phase 7: User Story 4 - Export the result as one folder per group (Priority: P2)

**Goal**: Move kept photos into per-group folders plus `Singles`, after an overview with an
unmarked warning and explicit confirmation; safe, verified, no overwrite.

**Independent Test**: Export a culled folder to an empty target and again with clashes; layout,
names and bytes as in contracts/export-layout.md; rejected/unmarked stay; nothing overwritten.

### Tests for User Story 4 ⚠️

- [X] T040 [P] [US4] Write tests in tests/unit/test_fs_move.py for src/laica/platform/fs_move.py: same-volume no-clobber move refuses an existing target; copy-verify-remove path (forced) verifies SHA-256 and leaves no `.laica-part` on success or failure; fallback when hard links are unsupported (simulated `OSError(EPERM/ENOTSUP)`); move-back helper
- [X] T041 [P] [US4] Write tests in tests/unit/test_export.py: `plan_export` includes only KEEP items with all files (data-model.md ExportPlan.entries), counts unmarked (ExportPlan.unmarked_count), rejects a target inside the source (ExportPlan.target), builds folders per contracts/export-layout.md (≥ 2 members → own folder, singles → `Singles`, sanitising incl. reserved names, unique ` (n)` suffixes within one plan, `Singles` reserved, an existing same-name target folder reused with `exists=True` (data-model.md ExportPlan.folders), photo-wide file clash suffix); `execute` requires `ExportConfirmation.from_user(plan)` bound to the plan id, skips photos whose size/mtime changed, rolls back a photo if one of its files fails, stops between photos on cancel, cleans stale `.laica-part` files, never overwrites
- [X] T042 [P] [US4] Write tests in tests/ui/test_export_dialog.py: Mod+E opens the overview listing folders, counts, sizes; unmarked warning with "Show unmarked photos" (Mod+U) applying the unmarked filter; Move disabled until the confirmation checkbox is ticked; F2 renames a folder row and updates the group name; after a confirmed export (to tmp dirs) moved photos leave the gallery, `export_log` has rows, the summary states that undo cannot move files back
- [X] T043 [P] [US4] Extend tests/unit/test_removal_isolation.py and the ruff check so that only src/laica/core/finalize.py and src/laica/core/export.py may move/remove files, and only src/laica/core/export.py may import `laica.platform.fs_move`; add the `file.export` contract row to tests/ui/test_shortcut_contract.py
- [X] T044 [P] [US4] Write tests/integration/test_export_cross_volume.py that runs only when `LAICA_SECOND_VOLUME` points to a writable folder on another volume (skipped otherwise): cross-volume export moves and verifies files

### Implementation for User Story 4

- [X] T045 [US4] Implement src/laica/platform/fs_move.py: `same_volume(a, b)`, `move_no_clobber(src, dst)` (POSIX `os.link` + `os.unlink`, Windows `os.rename`; raises `FileExistsError` on clash; `LinkUnsupported` fallback signal), `copy_verify(src, dst)` (hidden `.laica-part`, SHA-256 while copying, fsync, re-read verify, no-clobber final name), `remove_source(src)` (research G11)
- [X] T046 [US4] Add ruff `banned-api` per-file exemptions for src/laica/core/export.py and src/laica/platform/fs_move.py and ban importing `laica.platform.fs_move` outside src/laica/core/export.py in pyproject.toml
- [X] T047 [US4] Implement src/laica/core/export.py: `ExportFolder`, `ExportPlan` (data-model.md ExportPlan.id, ExportPlan.target, ExportPlan.folders, ExportPlan.entries, ExportPlan.unmarked_count, ExportPlan.total_bytes), `ExportResult`, `sanitise_folder_name`, `plan_export(session, grouping, target, names)` and `ExportConfirmation` (same token pattern as finalize), `execute(plan, confirmation, progress, cancelled)` per contracts/export-layout.md Safety 1–7
- [X] T048 [US4] Add `SessionStore.apply_export_result(folder, result, plan)` in src/laica/core/session_store.py: remove moved items from the session and write `export_log` rows (data-model.md ExportLog) in one transaction; drop history entries of moved items in src/laica/core/history.py (research G13)
- [X] T049 [US4] Implement src/laica/ui/export_dialog.py: overview (target picker defaulting to `<parent>/<name> — export` and remembering `export.last_target_parent`, editable folder table, sizes, unmarked warning with Show unmarked, explanation text, confirmation checkbox, Move/Cancel), progress with cancel running `execute` in a worker thread, and the summary with Show in Finder/Explorer and the undo note
- [X] T050 [US4] Register `file.export` (Mod+E) with File-menu entry in src/laica/ui/main_window.py; after the export apply the result to store and model, refresh counts, sidebar and grouping

**Checkpoint**: full cull → compare → export workflow.

---

## Phase 8: User Story 5 - Name groups (Priority: P3)

**Goal**: Suggested names everywhere; rename by F2, double-click on the pill, or in the export overview.

**Independent Test**: Rename via gallery and export overview, merge a renamed with an unnamed group,
reopen; names kept and used for export folders.

### Tests for User Story 5 ⚠️

- [X] T051 [P] [US5] Write tests in tests/ui/test_groups.py (extend): F2 focuses the sidebar name field (showing the sidebar if hidden), typing a name + Enter saves it (data-model.md Group.name validation), Esc cancels and returns focus to the gallery, single keys typed in the field do not trigger actions, double-clicking the pill starts renaming, empty text restores the suggestion, names persist and follow merge/split rules; unnamed groups' suggestions update after membership changes
- [X] T052 [P] [US5] Add the contract row `group.rename` (F2) to tests/ui/test_shortcut_contract.py

### Implementation for User Story 5

- [X] T053 [US5] Make the sidebar group name an inline-editable `QLineEdit` (no focus by Tab or click-through; focus only via F2, click, or the pill) committing through `grouping.rename` + `apply_grouping_change` in src/laica/ui/sidebar.py and src/laica/ui/main_window.py; register `group.rename`
- [X] T054 [US5] Hit-test the name pill on double-click in src/laica/ui/gallery_view.py (pill rect from src/laica/ui/gallery_delegate.py) to start renaming instead of opening the large view

**Checkpoint**: all stories complete.

---

## Phase 9: Polish & Cross-Cutting Concerns

- [X] T055 [P] Add `--groups` to tests/tools/make_sample_folder.py writing the quickstart layout and `groups.json`
- [X] T056 [P] Add perf tests P7–P9 (quickstart.md) to tests/perf/test_budgets.py and record results in specs/003-photo-groups/checklists/validation.md
- [X] T057 [P] Update the Quick Start text in src/laica/ui/help_content.py (groups, comparison, export with `{key:…}` placeholders) and the shortcut overlay groups if needed in src/laica/ui/shortcut_overlay.py
- [X] T058 [P] Update README.md (groups, comparison, export layout and safety, new keys), CLAUDE.md (new modules, the second file-moving module rule, context C) and the constitution-facing note in specs/003-photo-groups/contracts/export-layout.md if anything changed
- [X] T059 Run `ruff check .`, `mypy src/laica/core`, full `pytest` (several runs for stability) and `pytest tests/perf -m perf`; record counts and numbers in specs/003-photo-groups/checklists/validation.md
- [ ] T060 Run the quickstart.md manual scenarios Q1–Q14 available on macOS, evaluate grouping on a real shoot for SC-001 (wrong joins ≤ 2 %, repairable splits ≥ 80 %), tune constants in src/laica/core/grouping.py if needed (bump `GROUPING_VERSION`), and record results and open items (Windows/Linux, second volume) in specs/003-photo-groups/checklists/validation.md

---

## Phase 10: User Story 7 - Group gallery, rejecting groups, key hints (revision 2026-11-30)

**Goal**: A row per group for picking the best of each; reject a group's unmarked photos or the
whole group; context key hints in the bottom-left corner (spec US7, FR-042–FR-047).

- [X] T061 [US7] Write tests in tests/ui/test_group_gallery.py: groups start on their own rows and in the first column, rows regrid with thumbnail size, Shift+X / Mod+Shift+X reject unmarked / whole group in one undoable step, auto-advance moves to the next group, header buttons (compare, reject unmarked, reject group), visible thumbnails follow the rows, key hints per mode and H toggles them; update contract rows in tests/ui/test_shortcut_contract.py (G → `view.group_gallery`, Shift+G → `view.groups`)
- [X] T062 [US7] Group-gallery layout in src/laica/ui/gallery_view.py (`set_group_rows`, free positions per group after every layout, painted headers with buttons, `header_action`, row-aware `visible_rows`) and header painting in src/laica/ui/gallery_delegate.py; `GalleryModel.group_rows` in src/laica/ui/gallery_model.py
- [X] T063 [US7] Key hints panel src/laica/ui/key_hints.py (situations gallery / groups / loupe / compare, labels from the registry, bottom-left, mouse-transparent)
- [X] T064 [US7] Wire `view.group_gallery` (G), `view.groups` (now Shift+G), `group.reject_rest` (Shift+X), `group.reject_all` (Mod+Shift+X), `view.key_hints` (H) in src/laica/ui/main_window.py with menu entries, preferences `view.group_gallery`, `view.key_hints` (data-model.md Preferences) in src/laica/core/models.py
- [X] T065 [US7] Update the Quick Start (src/laica/ui/help_content.py), README.md, CLAUDE.md and the feature documents (spec US7, contracts, research G7 revision, data model)

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: none.
- **Foundational (Phase 2)**: after Setup; blocks all stories.
- **US1 (Phase 3)**: after Foundational. MVP.
- **US2 (Phase 4)**: after US1 (edits operate on the shown grouping).
- **US6 (Phase 5)**: after Foundational; independent of US1/US2 except FR-041 (hide empty groups), which needs US1.
- **US3 (Phase 6)**: after US1 (needs groups); independent of US2 and US6.
- **US4 (Phase 7)**: after US1 (folders per group); uses US6's unmarked filter for "Show unmarked" (degrades to no button without it).
- **US5 (Phase 8)**: after US2 (rename is a grouping change) and US4 for the export-overview rename (T042 covers it).
- **Polish (Phase 9)**: after the desired stories.

### Within Each Story

Tests first (fail) → core (pure) → imaging/store → UI wiring. Contract rows before registering
the actions.

### Parallel Opportunities

- Phase 1: T002, T003.
- Phase 2: T004, T005 (tests) in parallel; T006 → T007 → T008 sequential (shared models/store); T009 independent.
- US1: T010–T013 in parallel; T014 in parallel with T016/T017 groundwork; T015 after T014.
- US2: T022–T025 in parallel.
- US6 can run in parallel with US2 or US3 by a second developer.
- US3: T034–T036 in parallel; T037 before T038 before T039.
- US4: T040–T044 in parallel; T045 → T046 → T047 → T048 → T049 → T050.
- Polish: T055–T058 in parallel.

## Parallel Example: User Story 1

```text
Task: "T010 tests/unit/test_similarity.py"
Task: "T011 tests/unit/test_grouping.py"
Task: "T012 tests/ui/test_groups.py"
Task: "T013 contract rows in tests/ui/test_shortcut_contract.py"
then
Task: "T014 src/laica/core/similarity.py"
Task: "T017 GroupRole + ordering in src/laica/ui/gallery_model.py"
```

## Parallel Example: User Story 4

```text
Task: "T040 tests/unit/test_fs_move.py"
Task: "T041 tests/unit/test_export.py"
Task: "T042 tests/ui/test_export_dialog.py"
Task: "T043 removal isolation + contract row"
Task: "T044 tests/integration/test_export_cross_volume.py"
```

## Implementation Strategy

### MVP First (User Story 1)

1. Phases 1–2.
2. Phase 3 (US1): grouped gallery, read-only.
3. **Stop and validate** with the `--groups` sample and one real shoot; tune constants early.

### Incremental Delivery

1. US1 → grouped gallery (commit).
2. US2 → corrections (commit).
3. US6 → filters (commit).
4. US3 → comparison (commit).
5. US4 → export (commit).
6. US5 → naming (commit).
7. Polish, validation record.

Each story is committed separately on branch `003-photo-groups` and keeps the full test suite
green.
