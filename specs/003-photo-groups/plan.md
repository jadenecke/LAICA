# Implementation Plan: Photo Groups, Best-of-Group Comparison and Grouped Export

**Branch**: `003-photo-groups` | **Date**: 2026-11-30 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/003-photo-groups/spec.md`, including the
clarifications of 2026-11-30.

## Summary

This feature turns a flat shoot into series and helps pick the best frame of each:
- **Groups** (US1, US2, US5): LAICA suggests groups of photos taken close together that look
  alike, biased towards more groups; shows them as faint alternating bands in the gallery with a
  small name pill; lets the user merge, split, move (keys or drag and drop), rename and regroup,
  all undoable and remembered.
- **Comparison** (US3): a 2×2 grid of a group's candidates (by stars, kept, or selection) with
  synchronised zoom; removing a photo rejects it and the grid refills.
- **Export** (US4): kept photos are moved, with all their files, into one output folder with a
  sub-folder per group and a shared `Singles` folder, after an overview with an unmarked warning
  and an explicit confirmation.
- **Filters** (US6): an unrated filter and clickable filter chips in the sidebar.

Technical approach: similarity uses classical descriptors (perceptual hash, colour layout,
histogram) computed from cached thumbnails in the existing process pool with NumPy, no new
dependency and no model (research G1). Grouping is a deterministic sequential segmentation per
day with time gaps, similarity thresholds and an anchor check against chaining (G2), first by time
only, then refined (G3). Groups, user edits and descriptors live in the catalog (schema v2, G4,
G5). Grouping changes share the undo history (G6). The gallery keeps its virtualised grid; the
delegate paints the bands (G7). Export is a second, isolated file-moving module with the same
plan-confirm-execute pattern as finalize and no-clobber, verified moves (G11).

See [research.md](research.md).

## Technical Context

**Language/Version**: Python 3.12 (unchanged)

**Primary Dependencies**: PySide6 6.12 (drag and drop, new page), Pillow (thumbnail decode),
NumPy 2.x (already installed as a rawpy dependency; now declared explicitly in `pyproject.toml`),
rawpy, exifread, send2trash, platformdirs. No new third-party packages.

**Storage**: SQLite catalog, schema version 1 → 2 (additive): `photo_group`, `group_member`,
`item_descriptor`, `export_log`; three new preference keys (data-model.md).

**Testing**: pytest, pytest-qt (offscreen; synthesised drag-and-drop, wheel and gesture events),
pytest-socket, ruff (incl. the extended `banned-api` allow-list), mypy strict on `core`. New
synthetic fixtures for bursts/scenes; perf tests P7–P9.

**Target Platform**: Windows 10+, macOS 13+, Linux (X11 and Wayland), as before.

**Project Type**: Desktop application (single project, `src/laica`).

**Performance Goals**: Time-only grouping ≤ 3 s after the metadata pass for 1,000 photos;
descriptors + refined grouping ≤ 120 s for 1,000 photos on CPU; group edits, comparison slide
and remove ≤ 100 ms; reopen with stored grouping ≤ 1 s (SC-002–SC-005). P1–P6 unchanged.

**Constraints**: Offline only; no writes into photo folders except the confirmed export move;
no GUI-thread I/O or image work; descriptor work never during a folder load (perf P4); every new
action in the registry; only `core/finalize.py` and `core/export.py` (through
`platform/fs_move.py`, which only `export.py` may import, like `platform/trash.py` for finalize)
may move or remove files.

**Scale/Scope**: ~25 new actions, 1 new shortcut context (C), 1 new page (comparison), 1 new
dialog (export overview + summary), 4 new core modules, schema migration, changes to ~10
existing modules.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Check | Status |
|-----------|-------|--------|
| I. Strictly Local | Descriptors and grouping run locally from cached thumbnails; no model download, no network | ✅ |
| II. Suggest, Never Decide | Groups are suggestions shown as such ("Series n", editable); grouping never changes marks, ratings or files; removing in the comparison is an explicit user action (reject), undoable | ✅ |
| III. No Silent Deletion | Export moves files only after an overview listing every folder, count and size, an explicit confirmation bound to the plan, no-clobber moves, verification across volumes, no split photos; rejected files still leave only via Finalize; file moving isolated in `core/export.py` and enforced by lint and tests | ✅ (see Complexity Tracking) |
| IV. Fast and Responsive | Time-only grouping first; descriptors in the process pool after load, batched, cancellable; gallery stays virtualised; P1–P6 guarded by perf tests, P7–P9 added | ✅ |
| V. CPU-First | NumPy/Pillow on CPU, ~1–3 ms per photo, cached in the catalog | ✅ |
| VI. Stack-Aware | Groups contain items (JPG+RAW = one); user can confirm, split, merge, ungroup; decide per group in the comparison; export keeps all stack files together | ✅ |
| VII. Keyboard-First | Every action has a key (contract); comparison fully keyboard driven; undo covers grouping | ✅ |
| VIII. Portability | Export rules for names, reserved names, hard-link support and cross-volume moves defined per platform; no platform-only dependency | ✅ |
| IX. Minimal Design | Faint bands and a small pill instead of headers; grouping can be switched off; comparison reuses the dark loupe look | ✅ |
| Output Standards | Documented, user-visible layout (`export-layout.md`), stacks kept together, no silent overwrite | ✅ |

**Post-design re-check (after Phase 1)**: unchanged — all gates pass. The only structural addition
is the second file-moving module, justified below.

## Project Structure

### Documentation (this feature)

```text
specs/003-photo-groups/
├── plan.md              # This file
├── research.md          # Phase 0: decisions G1–G14
├── data-model.md        # Phase 1
├── quickstart.md        # Phase 1: validation guide
├── contracts/
│   ├── keyboard-shortcuts.md
│   ├── grouping-rules.md
│   ├── export-layout.md
│   └── pointer-input.md
├── checklists/requirements.md
└── tasks.md             # Phase 2 (/speckit-tasks)
```

### Source Code (repository root)

```text
src/laica/
├── core/
│   ├── models.py            # + Group, GroupOrigin, GroupingChange, ExportPlan/Result types, prefs
│   ├── similarity.py        # NEW: Descriptor, compute_descriptor(image), similarity()
│   ├── grouping.py          # NEW: Grouping, suggest(), merge/split/move/rename, names, order
│   ├── export.py            # NEW: plan_export(), ExportConfirmation, execute() — moves files
│   ├── history.py           # union of DecisionChange | GroupingChange
│   └── session_store.py     # schema v2 + migration; groups, descriptors, export_log
├── imaging/
│   └── decode_pool.py       # + descriptor_batch_task
├── platform/
│   └── fs_move.py           # NEW: no-clobber link/rename/copy-verify per OS; importable only by export.py
└── ui/
    ├── gallery_model.py     # group-aware order, GroupRole, unrated filter
    ├── gallery_delegate.py  # bands, name pill, day mark, drop indicator
    ├── gallery_view.py      # drag and drop between groups
    ├── compare_view.py      # NEW: CompareView, CompareTile, ComparisonSession
    ├── export_dialog.py     # NEW: overview (editable names, warning, confirmation) + summary
    ├── sidebar.py           # Group section (editable name), clickable filter chips
    ├── shortcuts.py         # context C, key name F2
    ├── help_content.py      # Quick Start: groups, comparison, export
    └── main_window.py       # wiring, Group menu, actions, background grouping

tests/
├── helpers/scenes.py        # NEW: synthetic burst/scene/pan image generator
├── tools/make_sample_folder.py   # + --groups
├── unit/test_similarity.py, test_grouping.py, test_export.py, test_fs_move.py,
│        test_store_migration_v2.py, test_history_grouping.py
├── ui/test_groups.py, test_group_dnd.py, test_compare.py, test_export_dialog.py,
│      test_filters_unrated.py, test_shortcut_contract.py (+ rows)
├── integration/test_export_cross_volume.py   # opt-in where a second volume exists
└── perf/test_budgets.py     # + P7–P9
```

**Structure Decision**: Single project, existing layering (`ui → imaging/core/platform`,
`imaging → core`, `core` without Qt). New pure logic in `core/similarity.py`,
`core/grouping.py`, `core/export.py`; OS-specific move primitives in `platform/fs_move.py`; UI in
two new modules plus extensions of existing ones.

## Implementation notes

- **Order of work**: US1 (descriptors, grouping, display) → US2 (edits, persistence, undo, DnD) →
  US6 (filters; small, unblocks export warning flow) → US3 (comparison) → US4 (export) → US5
  (names; suggested names already land in US1, rename UI here).
- **Gallery order**: when grouping is on and sorting is by capture time, `sort_items` orders by
  (group start time, capture time, name). With "sort by file name" groups are hidden (spec edge
  case); the sidebar says "Groups shown when sorted by capture time".
- **Background work**: after `metadata_settled`, time-only grouping runs immediately (pure Python,
  < 20 ms for 1,000 items); descriptor batches are queued at a new `Priority.ANALYSIS`, below all
  thumbnail work, so scrolling always comes first; each completed day is re-segmented in a worker thread and applied on the GUI thread
  with the current key preserved.
- **Sidebar**: new "Group" section between Progress and Photo: editable name (QLineEdit, focus
  only via F2 or click), "Photo 3 of 12", kept/rejected counts in the group. Filter section always
  visible with chips.
- **Read-only catalog**: grouping is computed and shown, edits are blocked with a message.

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| A second file-moving path (`core/export.py` + its OS primitives in `platform/fs_move.py`), beside `core/finalize.py` + `platform/trash.py` | The user chose "move kept photos" for export (clarification Q2); moving out of the source folder removes the source files | Putting moves into `finalize.py` mixes two flows with different confirmations and results in one module; copy-only export was rejected by the user. The new module follows the same plan → confirmation → execute pattern, and the lint allow-list and isolation test name exactly these two modules |
