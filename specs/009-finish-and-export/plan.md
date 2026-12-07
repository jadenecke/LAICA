# Implementation Plan: Finish and Export

**Branch**: `009-finish-and-export` | **Date**: 2026-12-08 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/009-finish-and-export/spec.md`

## Summary

Four changes to how a shoot is culled and finished.

**Finish step (US1, US2)**
- One **Finish overview** replaces the Finalize and Export overviews. It has three parts:
  - export: the kept photos, by folder, with their final names;
  - Trash: every file of the rejected photos;
  - stay: the unmarked photos, which are left alone.
- One confirmation runs both parts. The export runs first, then the Trash part.
- **Finish this group** uses the same overview, limited to one group whose photos are all
  decided.
- The core gets a small `core/finish.py`. It combines the existing `plan_export` /
  `plan_removal` and their executions under one confirmation. The safety rules stay in
  `export.py` and `finalize.py`, which are the only modules that move or remove files.

**Names (US3)**
- Exported files are named `YYYY-MM-DD_NNNN_<original>`.
- The number is one running number per export folder. A later finish continues after the
  highest number already in that folder.

**Auto-advance (US4)**
- After Keep or Reject, the selection goes to the next undecided photo. This uses the existing
  `core/navigation.find_unmarked` over the shown order.

**Comparison zoom (US5)**
- Each slot gets its own `ViewerState`, plus a **Link zoom** switch (key `L`, preference
  `compare.link_zoom`, off by default).

## Technical Context

**Language/Version**: Python 3.12

**Primary Dependencies**: unchanged (PySide6, Pillow, NumPy, OpenCV headless, onnxruntime).
No new library.

**Storage**: no schema change.
- After a finish, `SessionStore.apply_export_result` and `apply_finalize_result` run as today, in
  that order.
- New preferences: `finish.prefix` (default on), `finish.export_on` / `finish.trash_on`
  (default on), `compare.link_zoom` (default off).

**Testing**: pytest + pytest-qt (offscreen), mypy strict, ruff.
- New unit tests: `core/finish.py`, names / numbering, auto-advance target.
- New UI tests: Finish overview, group finish, comparison zoom.

**Target Platform**: Windows, macOS, Linux (unchanged).

**Project Type**: Desktop application (single project, `src/laica`).

**Performance Goals**:
- The Finish overview for 1,000 photos opens in ≤ 1 s. This is today's export overview plus a
  bounded scan of the target folder; the plan is built off the GUI thread when it would take
  longer.
- Key → mark ≤ 50 ms, unchanged: the next undecided photo is found by one linear pass over the
  shown rows (≤ 0.5 ms for 10,000).
- Comparison zoom response within today's comparison budget (004-P10 style p95 ≤ 100 ms).

**Constraints**:
- Constitution III: one overview lists every file to be removed, and nothing moves before the
  confirmation.
- Only `core/finalize.py` and `core/export.py` (through `platform/fs_move.py`) move or remove
  files; `core/finish.py` only calls them.
- Undo history: the exported and trashed photos leave it, as today.

**Scale/Scope**: shoots up to 10,000 photos; one export folder may already hold earlier exports.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Check | Status |
|-----------|-------|--------|
| I. Strictly Local | No network; no new dependency | ✅ |
| II. Suggest, Never Decide | Only the user's marks decide what is exported or trashed; unmarked photos stay; a group can be finished only when the user decided all its photos | ✅ |
| III. No Silent Deletion | One overview lists every file to be removed (all files, all stack frames) with counts and size, and one explicit confirmation is needed; the Trash is used, and permanent deletion stays a separate question; the per-group finish is the same explicit step; originals are never renamed in place (the prefix applies only to moved files in the export folder) | ✅ |
| IV. Fast and Responsive | Plan building and execution run off the GUI thread; the auto-advance search is O(n) over shown rows; per-slot zoom costs as much as today's shared zoom | ✅ |
| V. CPU-First | Unchanged | ✅ |
| VI. Stack-Aware | Stacks keep their export sub-folders; a closed stack counts as decided only when all its frames are; the Trash part lists all frames | ✅ |
| VII. Keyboard-First | Finish `Mod+Enter`, Finish (export part first) `Mod+E`, Finish this group `Mod+Shift+Enter`, Link zoom `L`; every overview control has a key (contracts/keyboard-shortcuts.md) | ✅ |
| VIII. Portability | Names use only `0-9`, `-`, `_` before the original name; the existing name rules (sanitising, 120 characters for folders, clash suffix) still apply | ✅ |
| IX. Minimal Design | Two overviews become one; the export section and the Trash section can each be switched off | ✅ |

**Post-design re-check (after Phase 1)**: unchanged; all gates pass. No Complexity Tracking
entries.

## Project Structure

### Documentation (this feature)

```text
specs/009-finish-and-export/
├── plan.md, research.md, data-model.md, quickstart.md
├── contracts/
│   ├── finish-overview.md      # what the overview shows, switches, run order, results
│   ├── export-names.md         # prefix and numbering rules
│   ├── comparison-zoom.md      # per-photo zoom and Link zoom (replaces parts of 003 pointer-input)
│   └── keyboard-shortcuts.md   # changed and new keys
└── tasks.md                    # /speckit-tasks
```

### Source Code (repository root)

```text
src/laica/core/
├── finish.py            # NEW: FinishScope, FinishPlan, FinishConfirmation, plan_finish, execute (calls export / finalize)
├── export.py            # plan_export(..., keys=, prefix=): scope filter, date + number names, highest number in target
├── finalize.py          # plan_removal(..., keys=): scope filter
└── navigation.py        # next_undecided(): find_unmarked forward with wrap, "all decided"
src/laica/ui/
├── finish_dialog.py     # NEW: the Finish overview (context F): export panel + Trash panel + stay line
├── export_panel.py      # NEW: the export part, from today's export_dialog.py body (target, folder tree, names)
├── removal_panel.py     # NEW: the Trash part, from today's finalize_dialog.py body (files, ticks, take out)
├── finalize_dialog.py   # removed (replaced by finish_dialog + removal_panel)
├── export_dialog.py     # removed (replaced by finish_dialog + export_panel)
├── compare_view.py      # per-slot ViewerState, Link zoom
├── window/decisions.py  # open_finish(scope), auto-advance via next_undecided
├── window/groups.py     # finish_group(), comparison link zoom action; open_export → open_finish(export first)
├── main_window.py       # actions: cull.finalize / file.export → Finish, cull.finish_group, compare.link_zoom; context E keys folded into F
└── help_content.py      # Quick Start: Finish, Finish this group, Link zoom
tests/
├── unit/test_finish.py, unit/test_export_names.py, unit/test_navigation.py (+ next_undecided)
├── ui/test_finish_dialog.py (replaces test_finalize_dialog / test_export_dialog parts), ui/test_finish_group.py
├── ui/test_auto_advance.py, ui/test_compare_zoom.py
└── ui/test_shortcut_contract.py   # 009 rows
```

**Structure Decision**: Keep the two safe executors (`export.execute`, `finalize.execute`) as
they are and add a thin `core/finish.py` that plans both and runs them in order under one
confirmation (research R1). The two overview bodies become panels that one dialog hosts, so
their tested behaviour (ticks, take out, rename, target checks) carries over (research R2).

## Complexity Tracking

None.
