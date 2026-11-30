# Implementation Plan: Help Menu, Gesture Zoom and Quality-of-Life Improvements

**Branch**: `002-help-zoom-qol` | **Date**: 2026-11-30 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/002-help-zoom-qol/spec.md`, including the
clarifications of 2026-11-30.

## Summary

This feature makes LAICA easier to learn and faster to drive with a mouse or trackpad:
- **Help** (US1): a searchable shortcut reference window that can stay open while culling, a
  quick-start page and an About screen, all generated from the existing action registry so they
  never disagree with the real keys.
- **Zoom** (US2): the large view's fixed zoom levels become a continuous scale from fit to 200 %.
  The mouse wheel and trackpad pinch zoom at the pointer, a two-finger swipe pans, and the keys
  step through the familiar stops. Pinch and Mod+wheel resize gallery thumbnails.
- **Quality of life** (US3–US7): jump to the next unmarked photo (N / Shift+N), an exposure info
  panel in the large view (I), recent folders and reopen-at-start, full screen (F) and hidden
  chrome (Tab), and show-in-file-manager / copy-path.

Technical approach: no new dependencies and no schema change. The zoom model in `core/zoom.py`
moves from an enum to a float with pure, tested functions. Input classification uses Qt's
device type, scroll phases and pixel deltas (research H5). Exposure data is read on demand in the
decode pool, not at load time, so the P4 budget is not touched (H7). New preferences use the
existing `preference` table. The registry's key filter is scoped to the main window and skips text
fields, so the new search field works (H1).

See [research.md](research.md).

## Technical Context

**Language/Version**: Python 3.12 (unchanged)

**Primary Dependencies**: PySide6 6.12 (installed; ≥ 6.8 required) for `QNativeGestureEvent`,
`QPointingDevice`, `QtDBus` (Linux reveal). Existing: rawpy, Pillow, exifread, send2trash,
platformdirs. No new packages.

**Storage**: Existing SQLite `preference` table, four new keys (data-model.md). No new tables or
columns; no migration.

**Testing**: pytest, pytest-qt (offscreen, synthesised wheel and native-gesture events),
pytest-socket, ruff, mypy strict on `core`. Perf suite gains a zoom-update test.

**Target Platform**: Windows 10+, macOS 13+, Linux (X11 and Wayland), as feature 001.

**Project Type**: Desktop application (single project, `src/laica`).

**Performance Goals**: Each zoom update ≤ 100 ms at the 95th percentile on a 24 MP photo, anchor
drift ≤ 2 px (SC-003); jump to next unmarked ≤ 100 ms; feature 001 budgets P1–P7 unchanged
(SC-007).

**Constraints**: Offline only; no file changes in photo folders; no GUI-thread I/O (exposure
reads and recent-folder availability checks run off the GUI thread); every new action in the
registry.

**Scale/Scope**: About 11 new actions, 1 new window, 2 new dialogs/pages, ~4 new modules, changes
to ~8 existing modules.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Assessment |
|-----------|------------|
| I. Strictly Local | ✅ No network use. About and Quick Start are bundled; licences are a static table. Reveal uses local OS mechanisms (D-Bus session bus on Linux, no network). |
| II. Suggest, Never Decide | ✅ No automatic decisions. Jump-to-unmarked only moves the selection. |
| III. No Silent Deletion | ✅ No file operations. Reveal and copy path are read-only; the ruff ban and removal-isolation test still cover every module. |
| IV. Fast and Responsive | ✅ Zoom repaints from memory with fast transform during gestures (H6); exposure data is read in the decode pool on demand (H7); recent-folder checks off the GUI thread (H9). Perf tests added. |
| V. CPU-First | ✅ No AI or heavy algorithms. |
| VI. Stack-Aware | ✅ Info, reveal and copy act on the item; a pair uses its JPG (spec US7). |
| VII. Keyboard-First | ✅ with one note: every new culling-relevant action has a key and appears in the reference and the "?" sheet. "About LAICA" has no dedicated key (menu-reachable by keyboard); see Complexity Tracking. The reference itself improves discoverability, which this principle requires. |
| VIII. Cross-Platform | ✅ with platform notes: macOS cannot hide its global menu bar (only the status bar hides there); Linux reveal falls back to opening the folder when the file manager lacks the D-Bus interface; gesture support depends on the system reporting gestures (wheel and keys always work). All documented in the quickstart and README. |
| IX. Minimal, Modern Design | ✅ The reference is a separate window (doesn't shrink the photo area), the info panel and zoom label are small overlays, and Tab hides chrome as the principle asks. |
| Formats and output | ✅ Not affected. |

**Post-design re-check (after Phase 1)**: unchanged. The design adds no dependency, no schema
change and no file operations; the only deviation is the About shortcut below.

## Project Structure

### Documentation (this feature)

```text
specs/002-help-zoom-qol/
├── plan.md              # This file
├── research.md          # Phase 0: H1–H13
├── data-model.md        # Phase 1: ViewerState change, ExposureInfo, preferences
├── quickstart.md        # Phase 1: validation guide
├── contracts/
│   ├── keyboard-shortcuts.md   # new and changed keys, menus
│   └── pointer-input.md        # wheel, trackpad and gesture behaviour
├── checklists/
│   └── requirements.md
└── tasks.md             # Phase 2 (/speckit-tasks)
```

### Source Code (repository root)

```text
src/laica/
├── app.py               # CHANGED: reopen last folder at start
├── core/
│   ├── models.py          # CHANGED: ViewerState.scale replaces ZoomLevel; ExposureInfo
│   ├── zoom.py            # CHANGED: continuous scale, stops, anchor maths, carry-over
│   ├── navigation.py      # NEW: find_unmarked()
│   ├── metadata.py        # CHANGED: read_exposure(), format_exposure()
│   ├── recent.py          # NEW: recent-folder list (parse, add, remove; pure)
│   └── session_store.py   # CHANGED: new SETTING_DEFAULTS keys
├── imaging/
│   └── decode_pool.py     # CHANGED: exposure_task()
├── platform/
│   └── reveal.py          # NEW: reveal(path) per platform
└── ui/
    ├── shortcuts.py           # CHANGED: Slash/N/I/F/F11/Tab keys; filter scoped to main window, skips text fields
    ├── shortcut_reference.py  # NEW: searchable reference window
    ├── help_content.py        # NEW: quick-start template, About text, licence table
    ├── help_dialogs.py        # NEW: Quick Start and About dialogs
    ├── shortcut_overlay.py    # CHANGED: footer pointing to the reference
    ├── loupe_view.py          # CHANGED: wheel/gesture zoom and pan, zoom label, info panel, fast/smooth paint
    ├── gallery_view.py        # CHANGED: pinch and Mod+wheel resize
    ├── toast.py               # NEW: transient message over the photo area
    ├── settings_dialog.py     # CHANGED: "Reopen last folder at start"
    ├── main_window.py         # CHANGED: actions, menus, recent folders, full screen, chrome, notify(), info jobs

tests/
├── unit/   test_zoom.py (rewritten for scales), test_navigation.py, test_exposure.py, test_recent.py
├── ui/     test_shortcut_reference.py, test_help.py, test_gesture_zoom.py, test_gallery.py (pinch),
│           test_info_panel.py, test_qol_actions.py (unmarked, full screen, chrome, reveal, recent),
│           test_shortcut_contract.py (extended)
├── helpers/raw_fixtures.py   # CHANGED: write exposure tags
└── perf/test_budgets.py      # CHANGED: zoom-update budget
```

**Structure Decision**: Same single-project layout and layering as feature 001
(`ui → imaging/core/platform`, `core` without Qt). New pure logic (zoom maths, navigation, recent
list, exposure parsing and formatting) goes into `core` so it is unit-tested without Qt;
platform-specific reveal goes into `platform`.

## Implementation order (for /speckit-tasks)

1. Foundations: shortcut filter scoping (H1), new key names in the chord normaliser, `notify()` +
   toast, preference defaults.
2. US1 help (reference, quick start, about, sheet footer, empty-page hint).
3. US2 zoom: core model first (tests), then loupe input and painting, then gallery.
4. US3 jump to unmarked; US4 info panel (core reader → pool task → panel).
5. US5 recent folders; US6 full screen and chrome; US7 reveal and copy.
6. Polish: contract test rows, perf test, README and CLAUDE.md, validation record.

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| FR-029 / Principle VII: "About LAICA" has no dedicated shortcut | It is opened rarely and is not part of culling; it stays keyboard-reachable through the menu bar, and macOS places it in the application menu by convention | A dedicated key would take a key slot and add noise to the reference for an action used once |
