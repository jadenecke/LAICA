# Implementation Plan: Image Type Recognition

**Branch**: `004-image-types` | **Date**: 2026-12-02 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/004-image-type-recognition/spec.md`

## Summary

LAICA recognises what kind of photo each item is (plain, in-camera composite such as HDR /
multiple exposure / pixel shift, frame of a bracket or panorama) and which photos belong together
as a stack. Recognition uses the camera's own markings first: a small pure-Python maker-note
reader for Fujifilm (verified on the user's samples), Canon, Nikon, Sony, OM System, Panasonic and
the EXIF composite field, run inside the existing metadata pass. Unmarked brackets are suggested
from setting patterns, and hand-held panoramas from image content (phase correlation of cached
thumbnails in the decode pool). Stacks are shown collapsed as one tile with a cover (by kind,
user-changeable); decisions on a closed stack apply to all frames; stacks are one candidate in the
comparison, never split across groups, and get their own sub-folder in the export. Continuous
bursts (Fujifilm CH / CL) stay plain, individual photos.

## Technical Context

**Language/Version**: Python 3.12

**Primary Dependencies**: PySide6, Pillow, NumPy (FFT for phase correlation), rawpy, exifread,
send2trash, platformdirs. No new third-party packages (research T1, T6).

**Storage**: SQLite catalog, schema version 2 → 3 (additive): `item_shot`, `stack`,
`stack_member`, `stack_dismissed`, `pano_pair`; one new preference key (data-model.md).

**Testing**: pytest, pytest-qt (offscreen), pytest-socket, ruff, mypy strict on `core`. New
generated maker-note test files for six makers + EXIF (research T12); synthetic bracket, burst and
panorama sequences; opt-in test on the user's `testdata/` samples; perf P10.

**Target Platform**: Windows 10+, macOS 13+, Linux (X11 and Wayland), as before.

**Project Type**: Desktop application (single project, `src/laica`).

**Performance Goals**: Types and camera-marked stacks appear with the metadata (no extra pass;
maker-note parsing ≤ 1 ms per file in the pool); pattern brackets ≤ 1 s and panorama analysis
≤ 30 s for 1,000 photos after descriptors (SC-004); opening / closing a stack and a decision on a
closed stack ≤ 100 ms; P1–P9 unchanged.

**Constraints**: Offline only; recognition never changes marks, ratings or files; no GUI-thread
I/O or image work; panorama analysis only after `metadata_settled` at `Priority.ANALYSIS`; every
new action in the registry; only `core/finalize.py` and `core/export.py` may move or remove files.

**Scale/Scope**: ~12 new actions, 4 new core modules (`makernotes`, `imagetypes`, `stacks`,
`panorama`), schema migration, changes to ~12 existing modules (gallery model / delegate / view,
sidebar, compare view, export, grouping, main window, help).

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Check | Status |
|-----------|-------|--------|
| I. Strictly Local | Maker notes parsed locally; panorama shifts from cached thumbnails on the CPU; no external tool, no network | ✅ |
| II. Suggest, Never Decide | Types and stacks are labels / groupings, shown with their evidence; pattern and panorama stacks are marked as suggestions and can be confirmed or dissolved; recognition never marks, rates or moves files; a decision on a stack is an explicit user action, undoable | ✅ |
| III. No Silent Deletion | Finalize and export list every frame of every stack; no new file-removing code; export sub-folders go through the existing confirmed, no-clobber export | ✅ |
| IV. Fast and Responsive | Markings in the existing metadata pass (process pool); pattern rules pure and cheap; panorama work batched after load, cancellable, cached per pair; stacks collapse via the filter proxy (no model rebuild) | ✅ |
| V. CPU-First | Phase correlation with NumPy FFT on 256 px thumbnails (~1 ms per pair) | ✅ |
| VI. Stack-Aware | This feature implements the principle's HDR / panorama / bracket stacks; JPG+RAW pairs stay one item; stacks are kept together in groups, comparison, finalize and export | ✅ |
| VII. Keyboard-First | Every new action has a key ([contracts/keyboard-shortcuts.md](contracts/keyboard-shortcuts.md)); stacks open / close and are judged by keyboard; undo covers stack edits | ✅ |
| VIII. Portability | Pure-Python reader, no platform-specific code; export names sanitised like group folders | ✅ |
| IX. Minimal Design | One small badge per tile (switchable), a frame-count badge on stack tiles, collapsed stacks reduce clutter | ✅ |
| Output Standards | Documented export layout with a sub-folder per stack ([contracts/export-layout.md](contracts/export-layout.md)) | ✅ |
| Quality gates | Detection tested with representative files: user samples (opt-in) and generated files with each maker's documented markings (clarification) | ✅ |

**Post-design re-check (after Phase 1)**: unchanged — all gates pass. No new file-moving module;
no Complexity Tracking entries.

## Project Structure

### Documentation (this feature)

```text
specs/004-image-type-recognition/
├── plan.md              # This file
├── research.md          # Phase 0: decisions T1–T12
├── data-model.md        # Phase 1
├── quickstart.md        # Phase 1: validation guide
├── contracts/
│   ├── type-markings.md
│   ├── stack-rules.md
│   ├── keyboard-shortcuts.md
│   └── export-layout.md
├── checklists/requirements.md
└── tasks.md             # Phase 2 (/speckit-tasks)
```

### Source Code (repository root)

```text
src/laica/
├── core/
│   ├── models.py            # + ShotInfo, StackKind/Origin, Stack, StackChange, prefs
│   ├── makernotes.py        # NEW: TIFF/maker-note walker; per-maker tag readers → ShotInfo
│   ├── imagetypes.py        # NEW: ShotInfo → ImageType (rule table of type-markings.md)
│   ├── stacks.py            # NEW: camera / composite / pattern stacks, covers, edits
│   ├── panorama.py          # NEW: phase correlation of two greyscale arrays → shift, peak
│   ├── metadata.py          # returns ShotInfo with ItemMetadata (JPG, RAF-embedded, TIFF RAWs, CR3)
│   ├── grouping.py          # stacks as units (no boundary inside a stack)
│   ├── export.py            # stack sub-folders
│   ├── history.py           # + StackChange
│   └── session_store.py     # schema v3 + migration; shots, stacks, dismissed, pano pairs
├── imaging/
│   └── decode_pool.py       # metadata task carries ShotInfo; + panorama_pair_task
└── ui/
    ├── gallery_model.py     # stack roles, collapse filter, type filters
    ├── gallery_delegate.py  # type badge, stack tile (count, kept/rejected), open-stack outline
    ├── gallery_view.py      # open / close stacks, decisions on closed stacks
    ├── compare_view.py      # stack = one candidate; comparison inside a stack
    ├── export_dialog.py     # stack sub-folders in the overview
    ├── sidebar.py           # Type section (description + evidence), type filter chips
    ├── shortcuts.py         # new actions
    ├── key_hints.py         # stack hints
    ├── help_content.py      # Quick Start: types and stacks
    └── main_window.py       # wiring, Stack menu, background stack recognition

tests/
├── helpers/makernotes.py    # NEW: generated EXIF/maker-note JPEGs per maker
├── helpers/scenes.py        # + bracket / panorama sequences
├── unit/test_makernotes.py, test_imagetypes.py, test_stacks.py, test_panorama.py,
│        test_store_migration_v3.py, test_history_stacks.py, test_export_stacks.py
├── ui/test_stacks_gallery.py, test_stack_compare.py, test_type_filters.py,
│      test_shortcut_contract.py (+ rows)
├── integration/test_user_samples.py   # opt-in when testdata/ exists
└── perf/test_budgets.py     # + P10 (stack recognition, 1,000 photos)
```

**Structure Decision**: Single project as in features 001–003; maker knowledge in `core`
(pure, mypy strict), pixel work in the decode pool, UI changes confined to existing views.

## Complexity Tracking

None.
