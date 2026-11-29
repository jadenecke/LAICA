# Implementation Plan: Core Culling Gallery

**Branch**: `001-core-culling-gallery` | **Date**: 2026-11-29 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/001-core-culling-gallery/spec.md`, including the
clarifications of 2026-11-29.

## Summary

This feature is LAICA's first usable culling loop:
- The user opens a folder. JPG and RAW files with the same base name are grouped into one item,
  and the items appear in a virtualised thumbnail gallery whose size can be changed.
- The user marks items keep, reject or unmarked and rates them 1–5 stars entirely from the
  keyboard, in the gallery or in a large view. The large view zooms through fit, 50%, 75% and
  100%, and the zoom carries over between items.
- Every decision can be undone and is saved straight away. A folder culled before is recognised
  by an EXIF fingerprint after it has been moved, and its marks are restored after asking.
- A finalize overview lists exactly which files will go to the system trash. Single files, such as
  the RAW of a rejected pair, can be unticked there before confirming.

Technical approach:
- A Python 3.12 desktop app using PySide6 (Qt Widgets).
- A pure-Python core (scan and pair, metadata and fingerprint, session store, history, zoom
  logic, finalize) with no Qt.
- Previews come from paired JPEGs or embedded RAW previews (rawpy and Pillow in draft mode), on a
  prioritised, zoom-aware thread pool. An optional full RAW processing step runs in a separate,
  cancellable process.
- State lives in SQLite (WAL) in the per-user data directory, with indexed fingerprints.
- File removal is isolated in one module and guarded by a two-phase plan and confirmation,
  enforced by a lint rule.

See [research.md](research.md).

## Technical Context

**Language/Version**: Python 3.12

**Primary Dependencies**:
- PySide6 ≥ 6.8 (GUI)
- rawpy ≥ 0.24 (LibRaw; embedded previews, full size, optional full processing)
- Pillow ≥ 11 (JPEG decode and scaling)
- exifread ≥ 3.0 (EXIF and maker notes; a small CR3 box reader of our own)
- send2trash ≥ 1.8.3 (system trash)
- platformdirs ≥ 4 (per-user directories)

**Storage**:
- SQLite (stdlib) session store in the per-user data directory, with fingerprint index and
  preferences ([contracts/session-store.md](contracts/session-store.md)).
- Disk cache of 512 px thumbnails in the per-user cache directory.
- Results of full RAW processing are kept in memory only.
- Nothing is written to photo folders.

**Testing**:
- pytest, pytest-qt and pytest-socket (blocks network access).
- A perf suite under `tests/perf`.
- ruff (including `banned-api`) and mypy (strict, core only).

**Target Platform**: Windows 10+, macOS 13+ (x86_64 and arm64), and Linux desktops (X11 and
Wayland), all x86_64 and arm64 where wheels exist.

**Project Type**: Desktop application (single project).

**Performance Goals**:
- First thumbnails ≤ 3 s for 1,000 pairs.
- Next item ≤ 100 ms (95th percentile, prefetched), also when zoomed in.
- Zoom change ≤ 100 ms.
- Input acknowledged ≤ 50 ms.
- Fingerprint lookup ≤ 500 ms, run in the background.

**Constraints**:
- Fully offline, with no network calls.
- CPU-only machines must meet every budget; full RAW processing is off by default and outside the
  budgets.
- The GUI thread never blocks.
- Original files are never modified.
- Files are removed only through confirmed finalize, and only the ticked files.
- Marks are never restored without the user's answer.
- Memory: at most 3 decoded full-resolution images (about 220 MB) plus a thumbnail LRU of about
  256 MB.

**Scale/Scope**:
- Folders of 1,000–5,000 items in a single session, and a store of up to about 50,000 items
  across sessions.
- Six screens or overlays: gallery, large view, finalize overview with result, restore banner,
  settings, and shortcut overview.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | How this plan complies | Status |
|-----------|------------------------|--------|
| I. Strictly Local | No network dependency or telemetry. pytest-socket fails any test that opens a socket. Fingerprints and full RAW processing are computed locally. | ✅ Pass |
| II. Suggest, Never Decide | This feature has no automated suggestions. A moved-folder match is only offered: restoring needs an explicit choice, never overwrites marks made in this session, and can be undone in one step. | ✅ Pass |
| III. No Silent Deletion | Reject is only a mark. All removal goes through `core/finalize.py`, using an immutable plan, a dialog-issued confirmation tied to the plan id, and re-checks of size and modification time. Unticking files can only reduce what is removed. The trash is the default and permanent delete needs a second confirmation. ruff `banned-api` forbids file removal anywhere else. State lives in the app's own catalog. | ✅ Pass |
| IV. Fast and Responsive | Prioritised, zoom-aware, cancellable background decoding. Embedded previews and draft-mode JPEG. Zoom re-paints from memory. Full RAW processing in a separate process that can be terminated. Fingerprint matching runs in the background and shows a banner that does not block culling. The perf suite (P1–P7) asserts the budgets. | ✅ Pass |
| V. CPU-First, GPU-Accelerated | This feature has no AI. Full RAW processing is opt-in (off by default) so CPU-only machines stay fast. The budgets are measured on a CPU-only reference machine. | ✅ Pass (N/A for GPU) |
| VI. Stack-Aware by Default | JPEG+RAW (+ sidecars) handled as one item for display, decisions and removal. Unticking single files in the overview is an explicit user override, and the sidecar rules keep `.xmp` files with their image. HDR, panorama and bracket grouping is deferred to a later feature (spec assumption). | ✅ Pass (partial scope, justified) |
| VII. Keyboard-First Workflow | Every action, including zoom, pan, tick/untick, restore and settings, has a shortcut ([contracts/keyboard-shortcuts.md](contracts/keyboard-shortcuts.md)). Keys that depend on the view are routed through one registry, so there are no clashes. A `?` overlay is included. Undo and redo cover all decisions, including restore. | ✅ Pass |
| VIII. Cross-Platform Portability | Only cross-platform dependencies with wheels for all three OSes. The CR3 reader is pure Python. Platform specifics (trash, directories) sit behind `laica/platform`. CI matrix on Windows, macOS and Linux. Fingerprints make matching independent of path, which helps when moving between machines. | ✅ Pass |
| IX. Minimal, Modern Design | Dark theme by default. Badges overlaid on the thumbnail corners. The restore prompt is a slim banner, not a modal dialog. The "preview resolution" and progress indicators are small overlays. Settings has only three options. | ✅ Pass |
| Output standards | The organised output structure is deferred to a separate feature at the user's request. Session state persists, can be resumed, and survives moving the folder. No file is moved or overwritten. | ✅ Pass (deferred by decision) |
| Quality gates | Deletion-safety tests (including unticked files and sidecar rules), CPU-only benchmarks, a tri-platform CI matrix and a no-network test are all planned. | ✅ Pass |

**Gate result**: PASS. There are no violations, so Complexity Tracking is not needed.

**Post-design re-check (after Phase 1)**: PASS. The data model, contracts and quickstart keep
every guarantee above.
- `execute()` removes only `entry.remove` files, and a confirmation is tied to one plan id, so a
  plan changed after confirmation cannot run.
- `apply_restore` writes only to items that are still untouched, and returns an undoable change.
- The store schema keeps state outside the photo folders.
- The shortcut contract gives each key exactly one meaning per context.

## Project Structure

### Documentation (this feature)

```text
specs/001-core-culling-gallery/
├── plan.md              # This file
├── research.md          # Phase 0 output (R1–R17)
├── data-model.md        # Phase 1 output
├── quickstart.md        # Phase 1 output (V1–V25, P1–P7)
├── contracts/
│   ├── core-api.md
│   ├── keyboard-shortcuts.md
│   └── session-store.md
├── checklists/
│   └── requirements.md
└── tasks.md             # Phase 2 output (/speckit-tasks)
```

### Source Code (repository root)

```text
pyproject.toml                    # deps, ruff (banned-api), mypy, pytest config
src/laica/
├── __main__.py                   # python -m laica [folder]
├── app.py                        # QApplication setup, theme, wiring
├── core/                         # pure Python, no Qt
│   ├── models.py                 # Item, ImageFile, enums, ViewerState, RemovalPlan/Result, SessionMatch
│   ├── formats.py                # extension → FileRole
│   ├── scanner.py                # scan_folder, diff_scan, pairing, sidecars (sidecar_of)
│   ├── metadata.py               # EXIF (exifread), CR3 box reader, RAF EXIF, full size
│   ├── fingerprint.py            # fingerprint(), match_items()
│   ├── zoom.py                   # available_levels, step, toggle, carry_over
│   ├── session_store.py          # SQLite store, session match, restore, finalize result, settings
│   ├── history.py                # undo/redo, incl. restore changes
│   └── finalize.py               # plan_removal(unticked), execute — ONLY module allowed to remove files
├── imaging/
│   ├── previews.py               # load_preview (rawpy embedded preview, Pillow draft, full size)
│   ├── thumbnail_cache.py        # memory LRU + disk cache
│   ├── prefetch.py               # PreviewScheduler, prioritised, zoom-aware thread pool
│   └── raw_develop.py            # RawDeveloper: single-worker process, cancellable
├── platform/
│   ├── paths.py                  # app_data_dir, app_cache_dir, path normalisation
│   └── trash.py                  # TrashBackend, SystemTrash (send2trash)
└── ui/
    ├── main_window.py            # window, menus, status counts (FR-020), folder drop
    ├── gallery_model.py          # QAbstractListModel over items + filter proxy
    ├── gallery_delegate.py       # thumbnail + badges painting
    ├── gallery_view.py           # QListView icon mode, size control
    ├── loupe_view.py             # large view: zoom, pan, preview notice, progress indicator
    ├── finalize_dialog.py        # overview with per-file ticks, permanent-delete confirm, result
    ├── restore_banner.py         # moved-folder prompt (non-blocking)
    ├── settings_dialog.py        # auto-advance, full RAW for zoom
    ├── shortcuts.py              # central, context-routed action registry
    ├── shortcut_overlay.py       # "?" overview
    └── theme.py                  # dark palette + style sheet

tests/
├── unit/                         # pairing, metadata/CR3, fingerprint/matching, zoom, store, history, finalize
├── integration/                  # scan → store → restore → finalize on temp folders; real trash on CI temp dirs
├── ui/                           # pytest-qt: key presses → state, zoom, ticks, banner, dialogs
├── perf/                         # budget assertions P1–P7 (marker: perf)
├── fixtures/raw/                 # small CC0 RAW samples incl. CR3, RAF, small-preview (Git LFS)
└── tools/make_sample_folder.py   # manual validation folder generator (with EXIF)
```

**Structure Decision**: A single project with a `src/` layout. The dependency direction is
`ui → imaging/core/platform` and `imaging → core`; `core` imports nothing from `ui` or Qt. Zoom and
fingerprint logic sit in `core` as pure functions, so they can be unit-tested without a display.
This keeps the deletion and restore guarantees easy to audit, and leaves room for later features
(AI flags, stack grouping, output organisation) as new modules under `core/` and `imaging/`.

## Complexity Tracking

No constitution violations. Not applicable.
