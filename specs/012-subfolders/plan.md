# Implementation Plan: Subfolders

**Branch**: `012-subfolders` | **Date**: 2026-12-17 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/012-subfolders/spec.md`

## Summary

Opening a folder lists the photos of the whole tree below it. A photo is identified by its path
relative to the opened folder (`B/C/img_1`); its files carry relative names (`B/C/IMG_1.JPG`), so
every `folder / file.name` in the code keeps working, and the folder's own photos keep the keys
they have in existing catalogs (no migration). The subfolder is the outermost level of order and
separation: the gallery sorts by folder (own photos first, then natural name order, depth first)
and then as before; a folder heading, stronger than a day's mark, opens each folder's section; and
group and stack suggestions run per folder, so they never mix folders. Joining folders by hand is
refused. A group's suggested and content name starts with its folder's name ("Card10 · …"); the
export stays flat, as if every photo came from one folder, and gets distinct group folders from
these names. The Trash removal works per relative path. A preference "Include subfolders" (default on) switches back to the top level
without losing or "missing" subfolder decisions; a tree of more than 20,000 photos asks first
([research](research.md)).

## Technical Context

**Language/Version**: Python 3.12

**Primary Dependencies**: PySide6; no new dependency

**Storage**: the existing catalog (SQLite). No schema change: `item.base_key` and `item_file.name`
hold relative POSIX paths for subfolder photos; a preference `folders.subfolders`

**Testing**: pytest (unit: scanner, ordering, grouping/stacks per folder, export layout, store
scope; UI: headings, navigation, refusal, setting; perf: P1 with a tree), synthetic fixtures in
`tmp_path`

**Target Platform**: macOS, Windows, Linux desktop

**Project Type**: desktop app

**Performance Goals**: first thumbnails for 2,000 photos in 10 subfolders within 10 % of a flat
folder (SC-001, P1 ≤ 3 s); scanning stays `scandir`/`stat` only, off the GUI thread; folder
watching by polling one `stat` per scanned directory per second

**Constraints**: flat folders unchanged (SC-003, FR-015); only `finalize.py` / `export.py` touch
files; nothing written into photo folders; keys must be stable across platforms (POSIX separators,
case-folded like today)

**Scale/Scope**: trees of up to a few thousand photos in tens of folders, at any depth; ~15 source
files touched

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Check | Status |
|-----------|-------|--------|
| I. Strictly Local | Reads local directories only; no network | ✅ |
| II. Suggest, Never Decide | Folder boundaries only constrain suggestions; marks, ratings, user groups unchanged; turning subfolders off keeps their decisions (FR-013) | ✅ |
| III. No Silent Deletion | Removal still only through Finish with confirmation; the overview shows each file's folder (FR-011); out-of-scope photos are never treated as missing or pruned | ✅ |
| IV. Fast and Responsive | Recursive `scandir` on the worker that scans today; ordering and per-folder grouping are linear; watcher `stat`s on its own thread; large trees ask before any analysis (FR-014); P1 budget re-measured with a tree | ✅ |
| V. CPU-First | No new computation besides directory walking | ✅ |
| VI. Stack-Aware | Stacks are recognised per folder; a stack never spans folders; stack rules unchanged inside a folder | ✅ |
| VII. Keyboard-First | New actions "Next folder" / "Previous folder" get shortcuts in G and L ([contract](contracts/keyboard-shortcuts.md)) | ✅ |
| VIII. Portability | Relative POSIX keys; `pathlib` joins; skipped system folders cover macOS, Windows, Linux and NAS | ✅ |
| IX. Minimal Design | One heading per folder, no tree widget, no new panel | ✅ |

**Post-design re-check (after Phase 1)**: unchanged; all gates pass. No Complexity Tracking entries.

## Design

- `core/scanner.py`: `scan_folder(folder, *, subfolders=True, limit=None)` walks depth first with
  `os.scandir` (no symlinked directories, skip rules of [scan-rules](contracts/scan-rules.md)),
  groups files per directory as today and returns items whose `base_key` / file names are
  relative POSIX paths; `ScanResult`-style extra data: the scanned directories (for the watcher),
  unreadable ones, and whether `limit` was exceeded. New helpers `subfolder_of(key) -> str` and
  `folder_sort_key(subfolder)` (natural, own photos first).
- `core/models.py`: `Item.subfolder` (property from `base_key`); `display_name` stays the base name.
- `core/session_store.py`: `open(folder, scanned, *, scope)` reconciles only items inside the
  scope; stored subfolder items outside a top-level scope are neither loaded, flagged missing nor
  pruned (FR-013). Everything keyed by `base_key` already works with relative keys.
- `core/grouping.py`: `suggest` partitions by (subfolder, day) instead of day; `Grouping`'s day
  index and suggested names count per (subfolder, day); `sort_key` starts with the folder key;
  edits (`merge`, `move`, `split` targets) refuse cross-folder results (`FolderBoundaryError`).
  `suggested_name` (and `display_name` for content names) prefixes the folder label ("Card10 · ")
  when the folder has subfolders with photos; labels from `folder_labels(subfolders)` (last part,
  full path with " › " when last parts clash). User names untouched. `GROUPING_VERSION` 6 (flat
  folders give identical results and names).
- `core/stacks.py`: `recognise` runs per subfolder (frames partitioned); user stack edits across
  folders refused.
- `ui/gallery_model.py`: `sort_items` orders by folder key first (capture time and file name
  orders); `GroupInfo` gains `subfolder` and `folder_start`; a non-grouped gallery also gets folder
  headings (FR-005).
- `ui/gallery_view.py` / `gallery_delegate.py`: `flow_slots` starts a new line at a folder
  change; the folder heading is a full-width header line above the folder's first line (gallery
  and group gallery), styled stronger than the day mark; a flat folder has no heading.
- `ui/window/*`: `folder.next` / `folder.prev` actions (navigation in G and L); drop / move /
  merge refusal message; status folder box lists subfolders with counts and unreadable ones;
  large-tree question before the session opens; setting on the "Folder" settings page.
- `ui/folder_watcher.py`: watches the set of scanned directories (stat per directory, names when
  fresh); a changed parent mtime reveals new subfolders.
- `core/export.py`: layout unchanged (flat: group folders and one `Singles` directly in the
  target); group folder names come from `display_name`, which now carries the folder label;
  numbering in gallery order (folder, then capture time); file-name clashes across folders use the
  existing suffix rule.
- `core/finalize.py`: no logic change (relative names already join); `ui/removal_panel.py` shows
  the folder of each file.
- Docs: `CLAUDE.md`, Quick Start (folders), README feature list, contracts of 003/009 point here.

## Project Structure

### Documentation (this feature)

```text
specs/012-subfolders/
├── spec.md
├── plan.md              # this file
├── research.md          # S1–S9
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── scan-rules.md          # what is scanned, keys, skip rules, scope
│   ├── folder-order.md        # gallery order, headings, boundaries, group names, flat export
│   └── keyboard-shortcuts.md  # folder.next / folder.prev
├── checklists/
│   └── requirements.md
└── tasks.md             # /speckit-tasks
```

### Source Code (repository root)

```text
src/laica/
├── core/scanner.py           # recursive scan, relative keys, skip rules, limit
├── core/models.py            # Item.subfolder
├── core/session_store.py     # scope-aware reconciliation
├── core/grouping.py          # (subfolder, day) partitions, folder labels in names, boundary refusal, v6
├── core/stacks.py            # per-folder recognition
├── core/export.py            # flat layout kept; numbering in folder order
├── ui/gallery_model.py       # folder-first order, GroupInfo.subfolder / folder_start
├── ui/gallery_view.py        # folder lines and headings in flow_slots / rows
├── ui/gallery_delegate.py    # heading painting
├── ui/folder_watcher.py      # many directories
├── ui/removal_panel.py       # folder column
├── ui/status_items.py        # subfolders in the folder box
├── ui/settings_dialog.py     # Include subfolders
└── ui/window/{folder,groups,stacks,viewer}.py, main_window.py  # actions, refusal, large tree

tests/
├── unit/test_scanner.py, test_grouping.py, test_stacks.py, test_export*.py, test_session_store.py
├── ui/test_subfolders.py     # headings, navigation, refusal, setting, watcher
└── perf/test_budgets.py      # P1 with a tree (SC-001)
```

**Structure Decision**: Existing single-project layout. Scanning, keys, ordering and boundaries are
pure `core/` code; the window only shows headings, adds the navigation and asks the questions.

## Complexity Tracking

None.
