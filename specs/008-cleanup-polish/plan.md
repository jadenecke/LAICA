# Implementation Plan: Cleanup and Polish

**Branch**: `008-cleanup-polish` | **Date**: 2026-12-05 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/008-cleanup-polish/spec.md`

## Summary

A tidy-up of features 001–007, with no new feature.

**User-facing fixes**
- Finalize offers **Finish culling** when nothing is rejected, then offers to export.
- The view information and active filters move from the sidebar into the bottom status bar, as
  two new items with detail boxes (`Mod+Shift+V`, `Mod+Shift+K`).
- The histogram's grid lines show again.
- The first large-view steps after opening a folder are as fast as later ones.
- The flaky UI test is made reliable.

**Texts**
- README, Quick Start and About cover features 001–007 with consistent terms.
- A test checks every key named in the help.

**Maintainability**
- `ui/main_window.py` (4,538 lines) is split into area modules (mixins). The `MainWindow` API
  stays the same, so tests and behaviour stay unchanged.
- Type checks (strict) run over the whole program, not only `core` (100 findings today).
- Merged branches, dead code and outdated notes are removed.
- The temporary "store all faces" setting stays, clearly marked.

**Speed budgets**
- Repeatable results: every budget passes with the analysis off.
- Remaining exceptions with the analysis on are documented.

## Technical Context

**Language/Version**: Python 3.12

**Primary Dependencies**: unchanged (PySide6, Pillow, NumPy, OpenCV headless, onnxruntime on
macOS). No new library.

**Storage**: no schema change (catalog v5, `people.sqlite3` unchanged). The preference
`view.sidebar_layout` ignores sections that moved (research R7).

**Testing**:
- pytest and pytest-qt (offscreen), plus a stability run of the suite 10× (SC-001).
- The perf suite run 3× with the analysis off and once with it on (SC-002).
- mypy strict over `src/laica`; ruff unchanged.

**Target Platform**: Windows, macOS, Linux (unchanged).

**Project Type**: Desktop application (single project, `src/laica`).

**Performance Goals**:
- Constitution budgets: next photo ≤ 100 ms when prefetched (fit and 100 %), key → mark
  ≤ 50 ms; nothing slower than today.
- The status-bar boxes open in ≤ 50 ms.

**Constraints**:
- Behaviour, keys, menus, undo and stored data stay unchanged, except the listed fixes and the
  moved status-bar items (SC-006).
- Finishing with nothing rejected never touches a file.
- Nothing is pushed; only branches already merged into `main` are deleted.

**Scale/Scope**:
- About 12 new modules from the split.
- 2 new status items and 2 new actions; 1 dialog change.
- Docs: README, help, CLAUDE.md.
- About 100 type fixes.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Check | Status |
|-----------|-------|--------|
| I. Strictly Local | No network; no new dependency | ✅ |
| II. Suggest, Never Decide | No decision logic changes; "Finish culling" decides nothing on its own; export still needs its own confirmation | ✅ |
| III. No Silent Deletion | Finishing with nothing rejected touches no file; removal still only through the confirmed overview; removal-isolation lint and tests unchanged | ✅ |
| IV. Fast and Responsive | Cold-start large-view steps fixed (R3); status boxes are light; the split changes no work done on the GUI thread | ✅ |
| V. CPU-First | Unchanged | ✅ |
| VI. Stack-Aware | Unchanged | ✅ |
| VII. Keyboard-First | The new status boxes get keys (`Mod+Shift+V`, `Mod+Shift+K`); every existing filter / view key keeps working; Finish culling uses the confirm key | ✅ |
| VIII. Portability | No platform code changes beyond typing | ✅ |
| IX. Minimal Design | The sidebar becomes photo-only; folder-wide items move to the compact status bar | ✅ |

**Post-design re-check (after Phase 1)**: unchanged; all gates pass. No Complexity Tracking
entries.

## Project Structure

### Documentation (this feature)

```text
specs/008-cleanup-polish/
├── plan.md
├── research.md          # R1–R10
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── keyboard-shortcuts.md
│   └── status-bar.md
├── checklists/requirements.md
└── tasks.md             # Phase 2 (/speckit-tasks)
```

### Source Code (repository root)

```text
src/laica/ui/
├── main_window.py            # MainWindow(QMainWindow, *mixins): __init__, layout, actions, events (≤ ~1,500 lines)
├── window/                   # NEW package: one mixin per area (research R1)
│   ├── base.py               # WindowBase: attribute declarations for the type checker
│   ├── folder.py             # opening a folder, metadata pass, rescans, recent folders, restore
│   ├── groups.py             # photo groups, correcting groups, group gallery, comparison entry
│   ├── stacks.py             # stacks (feature 004)
│   ├── viewer.py             # large view, zoom, previews / thumbnails, full RAW, sharpness mask
│   ├── decisions.py          # decisions, filters, sorting, selection, finalize, export
│   ├── people.py             # people (feature 005)
│   ├── analysis.py           # suggestions (006), subjects (007), background work, job results
│   └── sidebar.py            # information sidebar updates
├── status_items.py           # + view item and filter item with their boxes
├── sidebar.py                # Filter and View sections removed
├── histogram.py              # grid lines over the areas
├── finalize_dialog.py        # "Finish culling" with an empty plan
└── help_content.py           # Quick Start / About texts for 001–007

README.md, CLAUDE.md          # updated
pyproject.toml                # mypy packages = ["laica"]
tests/
├── ui/test_status_items.py   # NEW: view / filter items and boxes
├── ui/test_finalize.py       # + finish with nothing rejected → export offer
├── ui/test_help.py           # + every key named in README / Quick Start exists
├── ui/test_histogram.py      # + grid lines visible
└── perf/test_budgets.py      # cold-start definition (R3), repeatable results
```

**Structure Decision**: Split `MainWindow` with **mixins** in a new `ui/window/` package rather
than separate controller objects. The public methods and attributes that tests, dialogs and
controllers use (`window.open_loupe()`, `window.rejects`, …) stay where they are, so the split
cannot change behaviour, and the full test suite guards it unchanged.

## Complexity Tracking

None.
