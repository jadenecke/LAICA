---
description: "Task list for feature 012: subfolders"
---

# Tasks: Subfolders

**Input**: Design documents from `/specs/012-subfolders/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/scan-rules.md,
contracts/folder-order.md, contracts/keyboard-shortcuts.md, quickstart.md

**Tests**: Included: the project tests every scan, ordering, grouping and export rule, and the
contracts list exact behaviour. Test trees are built in `tmp_path` from synthetic fixtures
(`tests/helpers/raw_fixtures.py`) or copies of `testdata/` photos; no private folder is used.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: US1 open a tree, US2 folder boundaries and headings, US3 folder navigation,
  US4 folder in group names and flat export, US5 subfolders on/off

---

## Phase 1: Setup

**Purpose**: Baseline and shared fixtures

- [X] T001 Record the baseline (`ruff check .`, `mypy`, `pytest`) in specs/012-subfolders/checklists/validation.md (new file)
- [X] T002 [P] Tree fixture helper `make_tree(root, layout)` in tests/helpers/trees.py: writes JPEG / RAW / sidecar files per relative path (synthetic, `raw_fixtures.write_jpeg` / `make_dng`), optional capture time and orientation per file, including the quickstart tree (own photos, `Card2/`, `Card10/`, `Card10/Detail/`, `.hidden/`, `@eaDir/`)

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Relative keys, the folder order and the recursive scan; flat folders unchanged

**⚠️ CRITICAL**: No user story work can begin until this phase is complete

- [X] T003 [P] Folder helpers in src/laica/core/folders.py (pure): `subfolder_of(key_or_name)`, `natural_key(part)`, `folder_order_key(path)` per data-model.md `Subfolder.order_key` (own photos first, depth first, natural order) and contracts/folder-order.md "Folder order"; `heading_name(path)` per data-model.md `Subfolder.name`; `folder_labels(paths)` per data-model.md `Folder label.label`; unit tests in tests/unit/test_folders.py (`Card2` < `Card10`, `A` < `A/x` < `B`, label clash → full path with " › ")
- [X] T004 Add the derived `Item.subfolder` property per data-model.md `Item.subfolder` in src/laica/core/models.py (directory part of `files[0].name`, original case; `""` for own photos); unit test in tests/unit/test_models_shot.py (or a new tests/unit/test_models_subfolder.py)
- [X] T005 Recursive scan in src/laica/core/scanner.py: `scan_folder(folder, *, subfolders=True, limit=None)` per contracts/scan-rules.md (depth first in folder order, skip rules, no symlinked directories, pairing within one directory), keys and names per data-model.md `Item.base_key`, `Item.files[].name`, `Item.display_name`; return the extra data of data-model.md `Scan result.directories`, `Scan result.unreadable`, `Scan result.over_limit` (e.g. a `ScanResult` with `items`, keeping a thin `scan_folder` → items wrapper only if callers need it); `diff_scan` unchanged
- [X] T006 [P] Scanner tests in tests/unit/test_scanner.py: tree listing and order, same name in two folders = two items, pairing only within a directory, sidecars tied per directory, hidden / system / symlinked directories skipped, unreadable directory reported, `limit` sets `over_limit` and returns own photos only, a flat folder gives exactly the old items (keys, names, display names)
- [X] T007 Switch the callers to the new scan in src/laica/ui/window/folder.py (`open_folder` worker and `_rescan`), passing `subfolders=True` for now and keeping `directories` / `unreadable` on the window for later tasks; regenerate src/laica/ui/window/base.py with `python -m tests.tools.window_base`
- [X] T008 Check the store with relative keys in tests/unit/test_session_store_base.py: open, save marks, reopen a tree; item_file names with `/`; moved-folder fingerprint match with relative names (src/laica/core/session_store.py and src/laica/core/fingerprint.py only if a test fails)

**Checkpoint**: A tree opens with every photo; flat folders behave exactly as before

---

## Phase 3: User Story 1 - Open a shoot with subfolders (Priority: P1) 🎯 MVP

**Goal**: All photos of the tree listed once, in folder order, under folder headings; decisions
persist

**Independent Test**: Open the quickstart tree: 15 photos in the order own, `Card2`, `Card10`,
`Card10/Detail`; marks survive close and reopen

### Tests for User Story 1

- [X] T009 [P] [US1] Ordering tests in tests/unit/test_gallery_order.py: `sort_items` by folder first for capture-time and file-name order (contracts/folder-order.md "Folder order"); flat folder order unchanged
- [X] T010 [P] [US1] UI tests in tests/ui/test_subfolders.py: open the tree, the shown keys in folder order, headings present with names per data-model.md `Subfolder.name`, no heading for a flat folder, marks in a subfolder survive reopen, large view / decisions on a subfolder photo (reads the right file)

### Implementation for User Story 1

- [X] T011 [US1] Folder-first order in src/laica/ui/gallery_model.py: `sort_items` / `sort_items_into` sort by `folder_order_key(item.subfolder)` first; grouped order keeps groups inside their folder; text search order unchanged (no headings)
- [X] T012 [US1] `GroupInfo.subfolder` and `GroupInfo.folder_start` per data-model.md `GroupInfo.subfolder`, `GroupInfo.folder_start` in src/laica/ui/gallery_model.py, set for every item (also when groups are off or not ready), plus `GalleryModel.has_subfolders`
- [X] T013 [US1] Folder headings in src/laica/ui/gallery_view.py and src/laica/ui/gallery_delegate.py: `flow_slots` starts a new line at a folder change; a full-width heading line (path per data-model.md `Subfolder.name` and photo count per data-model.md `Subfolder.count`) above the folder's first line in the gallery (bands on and off) and above its first group header in the group gallery; styled stronger than the day mark (theme constants in src/laica/ui/theme.py); not selectable, a click selects the folder's first photo; nothing when `has_subfolders` is false
- [X] T014 [US1] Watch the tree in src/laica/ui/folder_watcher.py: `watch(folder, directories)` polls every scanned directory (data-model.md `Scan result.directories`); availability still from the root; tests in tests/ui/test_folder_watcher.py (change in a subfolder triggers `changed`, new subfolder found via its parent)
- [X] T015 [US1] Status folder box lists subfolders with counts and unreadable folders (data-model.md `Scan result.unreadable`) in src/laica/ui/status_items.py; test in tests/ui/test_subfolders.py
- [X] T016 [US1] Large-tree question in src/laica/ui/window/folder.py: scan with `limit=20_000`; when `over_limit`, ask "Open all … / Only this folder" (a modal owned by the window with shortcuts per the registry rules) before the session opens; "Only this folder" opens with the top level for this opening only (scope per data-model.md `Scope`); test with a small patched limit in tests/ui/test_subfolders.py

**Checkpoint**: US1 works on its own: a tree opens, shows headings, persists decisions, picks up changes

---

## Phase 4: User Story 2 - Folders are the strongest separation (Priority: P1)

**Goal**: No suggested group or stack spans folders; edits that would mix folders are refused

**Independent Test**: `Card2` and `Card10` shot in the same minute end up in different groups;
dragging a `Card2` photo onto a `Card10` group changes nothing and shows the message

### Tests for User Story 2

- [X] T017 [P] [US2] Grouping tests in tests/unit/test_grouping.py: partition by (subfolder, day) (rule 0 of contracts/folder-order.md), same minute in two folders → two groups, days split inside a folder, "Series n" counted per folder and day, flat folder result identical to version 5, refused `merge` / `move` / drop targets raise `FolderBoundaryError` and change nothing
- [X] T018 [P] [US2] Stack tests in tests/unit/test_stacks.py: brackets / panorama / burst candidates across a folder change are not stacked; user stack of two folders refused
- [X] T019 [P] [US2] UI tests in tests/ui/test_subfolders.py: drop onto another folder's group and onto a boundary refused with "Groups stay within their folder"; move-to-group and merge refused; group gallery shows the folder heading above the folder's first group header

### Implementation for User Story 2

- [X] T020 [US2] Rule 0 in src/laica/core/grouping.py: `suggest` partitions by (`Item.subfolder`, day); `Grouping` day index per (subfolder, day); `sort_key` starts with `folder_order_key`; `FolderBoundaryError` in the edit functions (merge, move, drop / new group, split targets); `GROUPING_VERSION = 6` with its comment; contract note in specs/003-photo-groups/contracts/grouping-rules.md pointing to contracts/folder-order.md
- [X] T021 [US2] Per-folder stack recognition in src/laica/core/stacks.py (`recognise` partitions frames by subfolder) and the refusal of mixed user stacks in the stack edit functions
- [X] T022 [US2] Window handling in src/laica/ui/window/groups.py and src/laica/ui/window/stacks.py: catch `FolderBoundaryError`, `notify("Groups stay within their folder")` / `"Stacks stay within their folder"`, no history entry; drop-target highlighting in src/laica/ui/gallery_view.py does not offer another folder's group
- [X] T023 [US2] Group gallery folder headings in src/laica/ui/gallery_view.py `_place_rows` (folder heading line before the folder's first group header; header rects stay per group)

**Checkpoint**: US1 + US2: the gallery is organised by folder, and no group or stack mixes folders

---

## Phase 5: User Story 3 - Move between folders (Priority: P2)

**Goal**: One key to the next / previous folder in the gallery and the large view

**Independent Test**: `Mod+Alt+Down` walks the first photo of each folder; `Mod+Alt+Up` back

- [X] T024 [P] [US3] Contract rows for `folder.next` / `folder.prev` (contracts/keyboard-shortcuts.md) in tests/ui/test_shortcut_contract.py and navigation tests in tests/ui/test_subfolders.py (gallery and large view, last folder message, flat folder message)
- [X] T025 [US3] Register `folder.next` (Mod+Alt+Down) and `folder.prev` (Mod+Alt+Up) in src/laica/ui/main_window.py (contexts G, L, group "Navigate", View menu) and implement `folder_step(direction)` in src/laica/ui/window/decisions.py (next to `jump_stack`) using the proxy order and `Item.subfolder`; regenerate src/laica/ui/window/base.py
- [X] T026 [US3] Shortcut reference / Quick Start: add the actions to src/laica/ui/help_content.py (folder chapter) using `{key:folder.next}` / `{key:folder.prev}`

**Checkpoint**: US3 works with US1 alone (navigation does not need grouping)

---

## Phase 6: User Story 4 - Group names carry the folder; Finish exports flat (Priority: P2)

**Goal**: Suggested and content names start with the folder label; the export stays flat;
removal handles subfolders

**Independent Test**: Group names `Card2 · …`, `Card10 · …`, `Detail · …`; the export folder holds
only group folders and one `Singles`; rejected files of a subfolder go to the Trash

### Tests for User Story 4

- [X] T027 [P] [US4] Name tests in tests/unit/test_grouping.py and tests/unit/test_descriptions.py: label prefix per data-model.md `Folder label.label` (last part; full path with " › " on a clash; none for own photos and for flat folders), suggested group / single / content names per contracts/folder-order.md "Group names", user names untouched, content names unique across folders
- [X] T028 [P] [US4] Export tests in tests/unit/test_export.py: flat layout for a tree (no tree folders created), group folders named from the prefixed names, `Singles` holds singles of all folders with the " (2)" clash suffix, number prefix in gallery order across folders, target inside a subfolder refused
- [X] T029 [P] [US4] Removal tests in tests/unit/test_finalize_execute.py and tests/unit/test_finalize_plan.py (subfolder files moved to the test trash backend by relative name) and tests/ui/test_finish_dialog.py (overview shows each file's folder)

### Implementation for User Story 4

- [X] T030 [US4] Folder labels in names in src/laica/core/grouping.py: `Grouping` gets the labels (from `folders.folder_labels` over the items' subfolders, only when any subfolder has photos); `suggested_name` and `display_name` (content names) prefix `<label> · `; user names unchanged
- [X] T031 [US4] Band titles and pills in src/laica/ui/gallery_delegate.py: leave out the date after the label (`Card10 · 14-30 Series 1`), as `pill_text` does for unlabelled names today
- [X] T032 [US4] Content names in src/laica/core/descriptions.py (`content_names`): uniqueness and the distinguishing word stay per folder; the label prefix makes names unique across folders
- [X] T033 [US4] Export in src/laica/core/export.py: keep the flat layout; number order = gallery order (`grouping.sort_key`, folder first); confirm group folder names come from the prefixed `display_name`; no change to file moves (only `export.py` / `fs_move.py`)
- [X] T034 [US4] Removal overview in src/laica/ui/removal_panel.py: show the folder of each file (relative directory, `—` for own photos); no change in src/laica/core/finalize.py beyond what T029 shows is needed

**Checkpoint**: Finish works for a tree; flat folders export exactly as before

---

## Phase 7: User Story 5 - With or without subfolders (Priority: P3)

**Goal**: A setting switches between the whole tree and the top level without losing decisions

**Independent Test**: Mark a subfolder photo, turn the setting off (not listed, not missing),
on again: the mark is back

- [X] T035 [P] [US5] Store tests in tests/unit/test_session_store_base.py: `open(..., scope=TOP)` leaves subfolder rows untouched (not loaded, not missing, not pruned on the next open) per data-model.md `Scope`; `TREE` keeps today's missing / prune rules; groups load with in-scope members only
- [X] T036 [US5] Scope-aware reconciliation in src/laica/core/session_store.py: `open(folder, scanned, *, prune_missing=True, scope=Scope.TREE)`; out-of-scope rows skipped in loading, missing flags and pruning; group / stack / face loaders filter to in-scope keys where they load members
- [X] T037 [US5] Preference `folders.subfolders` (default `"true"`) in src/laica/ui/settings_dialog.py (General page, switch "Include subfolders" via `_switch`), applied by `apply_setting` in src/laica/ui/main_window.py by reopening the folder; src/laica/ui/window/folder.py passes `subfolders=` and `scope=` from it
- [X] T038 [US5] UI test in tests/ui/test_subfolders.py: off → own photos only, nothing missing; on → subfolder marks back (SC-004)

**Checkpoint**: All stories work independently

---

## Phase 8: Polish & Cross-Cutting Concerns

- [X] T039 [P] Perf: a tree fixture (2,000 photos in 10 subfolders) for P1 in tests/perf/conftest.py and tests/perf/test_budgets.py; compare with the flat folder (SC-001); record in specs/012-subfolders/checklists/validation.md
- [X] T040 [P] Docs: CLAUDE.md (scanner, keys, folder order, rule 0, names, scope, watcher), README.md feature list, Quick Start folder text in src/laica/ui/help_content.py, help chapter on Finish (flat export with folder names)
- [X] T041 Full checks (`ruff check .`, `mypy`, `pytest`, `pytest -m samples`) and the regression on `testdata/mixed` (flat: same order, groups, names; SC-003); record in specs/012-subfolders/checklists/validation.md
- [ ] T042 Walkthrough F1–F6 of specs/012-subfolders/quickstart.md with the user (offscreen screenshots by Claude only; the user runs the app)

---

## Dependencies & Execution Order

- **Setup (Phase 1)** → **Foundational (Phase 2)** → user stories.
- **US1** (P1) first: the order and headings that the other stories build on.
- **US2** (P1) needs US1's `GroupInfo.subfolder` and headings (T012, T013).
- **US3** (P2) needs only US1 (order); independent of US2.
- **US4** (P2) needs US2's per-folder grouping (T020) for the names; export / removal parts only
  need Phase 2.
- **US5** (P3) needs Phase 2 only (scan scope, store); can run in parallel with US2–US4.
- **Polish** after the stories it documents or measures.

### Within each story

Tests first (they fail), then core (`core/`), then window and view.

## Parallel Examples

- Phase 2: T003 and T006 (different files) after T005's signature is agreed; T004 alongside T003.
- US1: T009 and T010 together; T014 and T015 in parallel with T013.
- US2: T017, T018, T019 together; then T020 and T021 in parallel (different files).
- US4: T027, T028, T029 together; T033 and T034 in parallel with T030–T032.
- US5 (T035–T038) can run alongside US3 or US4.

## Implementation Strategy

1. **MVP**: Phases 1–3 (US1): a tree opens with headings and persistent decisions.
2. Add US2 (boundaries) — together with US1 this is what the user asked for.
3. Add US3 (navigation) and US4 (names, Finish), then US5 (setting).
4. Polish: perf with a tree, docs, regression, walkthrough.
