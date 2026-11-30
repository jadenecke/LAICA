---

description: "Task list for feature 002: help menu, gesture zoom and quality-of-life improvements"
---

# Tasks: Help Menu, Gesture Zoom and Quality-of-Life Improvements

**Input**: Design documents from `/specs/002-help-zoom-qol/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/keyboard-shortcuts.md,
contracts/pointer-input.md, quickstart.md

**Tests**: Included. Feature 001 is test-driven, and research H13 defines the test approach for
this feature (unit tests for pure `core` logic, pytest-qt UI tests with synthesised wheel and
gesture events, extended shortcut contract test, a perf test). Write each story's tests first and
check that they fail.

**Organization**: Tasks are grouped by user story so each story can be implemented and tested on
its own.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on unfinished tasks)
- **[Story]**: The user story the task belongs to (US1–US7)

## Path Conventions

Single project: `src/laica/`, `tests/` at the repository root (plan.md, Project Structure).

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Confirm the baseline before changing shared code.

- [X] T001 Run `ruff check .`, `mypy src/laica/core` and `pytest` on branch `002-help-zoom-qol` and record the baseline counts (235 passed, 1 skipped expected) in specs/002-help-zoom-qol/checklists/validation.md

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Shared changes that several stories need: key-event scoping, new key names,
preferences and a single feedback channel.

**⚠️ CRITICAL**: No user story work starts until this phase is complete.

- [X] T002 [P] Write tests for key dispatch scoping in tests/ui/test_shortcut_scope.py: a key press in a `QLineEdit` inside a separate top-level window must not trigger `cull.keep`; a key press aimed at the main window or its modal finalize dialog still dispatches (research H1)
- [X] T003 [P] Write tests for the new chord names in tests/ui/test_shortcut_contract.py::test_physical_digits (extend): `Key_Slash` → "Slash", Mod+Shift+7 with text "/" on a DE layout → "Mod+Slash", `Key_F11` → "F11", `Key_Tab` → "Tab", and `N`, `I`, `F` letters (research H2)
- [X] T004 Scope `ActionRegistry.eventFilter` in src/laica/ui/shortcuts.py: dispatch only for key presses on the native windows of the main window and its modal dialogs (`ActionRegistry.attach`, called from src/laica/ui/main_window.py instead of an app-wide filter in src/laica/app.py), and never when `QApplication.focusWidget()` is a `QLineEdit`, `QTextEdit`, `QPlainTextEdit` or `QAbstractSpinBox`; also run garbage collection on the GUI thread only (src/laica/ui/gc_guard.py) to fix a rare crash found here (research H1)
- [X] T005 Add key names "Slash", "F11", "Tab" (already named) and letters N/I/F to the chord normaliser and `_KEY_LABELS` in src/laica/ui/shortcuts.py; match the physical `/` key with Mod held, including layouts where `/` needs Shift (research H2)
- [X] T006 [P] Add defaults for the preferences `recent.folders` (`[]`), `startup.reopen_last` (`false`), `loupe.info_panel` (`false`) and `view.chrome_hidden` (`false`) to `SETTING_DEFAULTS` in src/laica/core/session_store.py (data-model.md Preferences)
- [X] T007 [P] Create the transient message widget `Toast` (rounded label at the top centre of its parent, fades out after 1.5 s, no focus, ignores mouse) in src/laica/ui/toast.py (research H10)
- [X] T008 Add `MainWindow.notify(text, ms=2500)` in src/laica/ui/main_window.py that shows the status-bar message, or a `Toast` over the central stack when the status bar is hidden; route every existing `statusBar().showMessage` call in that file through it (research H10)

**Checkpoint**: Full test suite still green; typing in a text field in another window no longer
triggers culling actions.

---

## Phase 3: User Story 1 - Look up keyboard shortcuts from the Help menu (Priority: P1) 🎯 MVP

**Goal**: A Help menu with a searchable shortcut reference that can stay open, a quick-start
page and an About screen.

**Independent Test**: Open Help ▸ Keyboard Shortcuts, search by name and by key, keep it open
while marking photos in the main window, and check every registered action is listed (spec US1).

### Tests for User Story 1

- [X] T009 [P] [US1] Write tests in tests/ui/test_shortcut_reference.py: every action with chords appears (SC-002); active-context group is first (data-model.md ShortcutReferenceEntry.context); search "rej" leaves only Reject rows; a single character "z" matches key names exactly, "mod+z" matches undo (data-model.md ShortcutReferenceEntry.search_text); "No shortcuts match" for no hits; Escape in the window closes it; typing "p" in the search field marks nothing; the window stays open after the main window regains focus and P marks a photo
- [X] T010 [P] [US1] Write tests in tests/ui/test_help.py: Help menu entries and their shortcut labels (FR-001); every `{key:<action id>}` placeholder in the quick-start template resolves to a registered action with chords; About shows the version from `importlib.metadata`, the local-only sentence and the licence table, under pytest-socket; the "?" sheet contains the Mod+/ footer (FR-008); the empty page text names the open and help keys (FR-009)

### Implementation for User Story 1

- [X] T011 [P] [US1] Create src/laica/ui/help_content.py: quick-start template (open folder, move, keep/reject/rate, large view and zoom incl. wheel and pinch, finalize; the keys of later stories are added by those stories) with `{key:<action id>}` placeholders, `render_quick_start(registry) -> str` (HTML), the About sentence, and the static licence table with `component_versions()` via `importlib.metadata` (research H3)
- [X] T012 [US1] Create src/laica/ui/shortcut_reference.py: non-modal top-level `ShortcutReference(registry, context_provider)` with a search `QLineEdit` and grouped list built from the registry on show and on context change; search over title, group, labels, specs and bare key names, single character = exact key match (research H1; data-model.md ShortcutReferenceEntry.title, ShortcutReferenceEntry.keys, ShortcutReferenceEntry.context, ShortcutReferenceEntry.search_text); Escape closes; themed like the overlay
- [X] T013 [P] [US1] Create src/laica/ui/help_dialogs.py: `QuickStartDialog` (non-modal `QTextBrowser`, external links off) and `AboutDialog` (version, local-only sentence, licence table) using help_content.py
- [X] T014 [US1] Register `help.reference` (Mod+Slash, global), `help.quick_start` (Shift+F1, global) and `help.about` (no chord) in src/laica/ui/main_window.py; build the Help menu as in contracts/keyboard-shortcuts.md (Menus), set `QAction.MenuRole.AboutRole` on About; open/raise the reference with the search field focused; notify the reference when the active context changes
- [X] T015 [P] [US1] Add the footer "Full list and search: Help ▸ Keyboard Shortcuts (<label of help.reference>)" to src/laica/ui/shortcut_overlay.py (FR-008)
- [X] T016 [US1] Build the empty-page text from registry labels in src/laica/ui/main_window.py (open key, "or drop a folder here", "?" and the reference key) (research H12, FR-009)
- [X] T017 [US1] Add the US1 rows of contracts/keyboard-shortcuts.md (`help.reference`, `help.quick_start`) to `CONTRACT` in tests/ui/test_shortcut_contract.py and run T009, T010 and the contract test until green

**Checkpoint**: US1 complete and testable on its own.

---

## Phase 4: User Story 2 - Smooth zoom with trackpad and mouse wheel (Priority: P1)

**Goal**: Continuous zoom from fit to 200 % with wheel and pinch anchored at the pointer,
two-finger pan, stepped keys from any scale, and pinch/Mod+wheel thumbnail resizing.

**Independent Test**: In the large view, zoom with pinch and wheel, check anchor and limits,
pan with a swipe, move to the next photo with the zoom kept; resize gallery thumbnails with the
same gestures (spec US2, contracts/pointer-input.md).

### Tests for User Story 2

- [X] T018 [P] [US2] Rewrite tests/unit/test_zoom.py for the scalar model: `clamp_scale` limits and snap-to-fit within 1 %; `zoom_by` keeps the anchor's image point within 2 px for several factors and anchors, and clamps the centre at edges; `next_stop` from arbitrary scales (0.63 → 0.75 / 0.5), skipping stops ≤ fit, 200 % top; `toggle`; `carry_over` keeps scale only if `new_fit < scale ≤ 2.0` (data-model.md ViewerState.scale, ViewerState.center)
- [X] T019 [P] [US2] Write tests in tests/ui/test_gesture_zoom.py with synthesised events sent to `LoupeView`: mouse wheel (angle delta only) zooms in and out ×≈1.19 per notch at the pointer, with and without Ctrl; trackpad wheel (pixel delta + `ScrollUpdate` phase) pans when zoomed and does nothing at fit; Ctrl + trackpad wheel zooms; `QNativeGestureEvent` ZoomNativeGesture zooms at its position; zoom stops at 200 % and at fit; zoom label visible after a change; + / − from a gesture scale go to the neighbouring stops; zoom carries to the next item; Z and double-click unchanged
- [X] T020 [P] [US2] Extend tests/ui/test_gallery.py: pinch and Ctrl+wheel change the thumbnail size smoothly within 96–512 px, keep the current item visible, persist the size; plain wheel still scrolls
- [X] T021 [P] [US2] Add a perf test to tests/perf/test_budgets.py: 30 wheel-zoom steps on a 24 MP photo in the large view, 95th percentile update ≤ 100 ms and anchor drift ≤ 2 px (SC-003, research H6)

### Implementation for User Story 2

- [X] T022 [US2] Replace `ZoomLevel` with `ViewerState.scale: float | None` and add `ZOOM_STOPS` and `MAX_SCALE` in src/laica/core/models.py (data-model.md ViewerState.scale, ViewerState.center)
- [X] T023 [US2] Rewrite src/laica/core/zoom.py as pure functions `fit_scale`, `effective_scale`, `clamp_scale`, `zoom_by(state, factor, anchor_rel, full, viewport)`, `next_stop`, `toggle`, `carry_over` per data-model.md ViewerState transitions and research H4
- [X] T024 [US2] Port src/laica/ui/loupe_view.py to the scalar model: `scale()`, `image_rect()`, `set_scale`, `toggle_zoom`, `step_zoom`, `pan`, `zoomed` (= `scale is not None`), resize carry-over, and the item label showing the percentage; keep existing loupe tests green (tests/ui/test_loupe.py updated for the new state field only)
- [X] T025 [US2] Add input handling to src/laica/ui/loupe_view.py: `wheelEvent` classifying trackpad vs mouse (device type, phase, pixel delta) and zooming or panning per contracts/pointer-input.md; `event()` handling `QNativeGestureEvent` ZoomNativeGesture; anchor at the event position (research H5)
- [X] T026 [US2] Add fast/smooth painting and the zoom label to src/laica/ui/loupe_view.py: smooth transform off during zoom and for 150 ms after, then one smooth repaint; percentage label for 1 s after the last change (research H6, FR-015)
- [X] T027 [US2] Update src/laica/ui/main_window.py for the scalar zoom: `zoom_toggle`/`zoom_step` call the new API; prefetch and `_maybe_develop` use `loupe.zoomed`; request full-RAW processing only when the scale needs more pixels than the preview has and 300 ms after the last zoom change (data-model.md ViewerState.scale, "zoomed" note)
- [X] T028 [US2] Add pinch and Mod+wheel resizing to `GalleryList` in src/laica/ui/gallery_view.py: scale thumbnail size by the gesture/wheel factor, at most one relayout per 16 ms, keep the current item centred, plain scroll unchanged (research H5, H6); size persisted through the existing view-state path
- [X] T029 [US2] Update the zoom rows in tests/ui/test_shortcut_contract.py titles if changed, update the zoom action titles in src/laica/ui/main_window.py ("Zoom in one step (50 / 75 / 100 / 200%)"), and run T018–T021 until green

**Checkpoint**: US1 and US2 both work on their own; P5 and P6 perf budgets still hold.

---

## Phase 5: User Story 3 - Jump to the next undecided photo (Priority: P2)

**Goal**: N / Shift+N move to the next / previous unmarked photo within the filter, wrapping.

**Independent Test**: Mark some photos with gaps, press N and Shift+N in gallery and large view,
with and without a filter (spec US3).

### Tests for User Story 3

- [X] T030 [P] [US3] Write tests in tests/unit/test_navigation.py for `find_unmarked(marks, start, direction)`: forward, backward, wrap-around, current item skipped, none left → `None`, empty list
- [X] T031 [P] [US3] Write tests in tests/ui/test_qol_actions.py::test_next_unmarked*: gallery selection moves and scrolls; large view changes item with zoom kept; a "kept" filter with nothing unmarked shows "No unmarked photos left" and does not move

### Implementation for User Story 3

- [X] T032 [P] [US3] Implement `find_unmarked` in src/laica/core/navigation.py (research H8)
- [X] T033 [US3] Register `nav.next_unmarked` (N) and `nav.prev_unmarked` (Shift+N) for G and L in src/laica/ui/main_window.py, building the mark list from the filter proxy order; add to the Cull menu; message via `notify()` (FR-020, FR-021)
- [X] T034 [US3] Add the US3 rows of contracts/keyboard-shortcuts.md to `CONTRACT` in tests/ui/test_shortcut_contract.py and run T030, T031 until green

**Checkpoint**: US3 works on its own.

---

## Phase 6: User Story 4 - Photo information in the large view (Priority: P2)

**Goal**: I toggles an info panel with file, time, camera, lens and exposure data, position, mark
and rating; state remembered.

**Independent Test**: Open photos with and without exposure EXIF, toggle the panel, step through
photos, restart (spec US4).

### Tests for User Story 4

- [X] T035 [P] [US4] Extend tests/helpers/raw_fixtures.py so synthetic JPEG, DNG, CR3 and RAF fixtures can carry LensModel, FocalLength, FNumber, ExposureTime, ISO and ExposureBiasValue
- [X] T036 [P] [US4] Write tests in tests/unit/test_exposure.py: `read_exposure` returns every field for JPEG, DNG, CR3 and RAF fixtures and `None` fields for files without them, never raises on a corrupt file (data-model.md ExposureInfo.lens, ExposureInfo.focal_length_mm, ExposureInfo.f_number, ExposureInfo.exposure_time_s, ExposureInfo.iso, ExposureInfo.exposure_bias_ev); `format_exposure` gives `1/250 s`, `0.6 s`, `2.5"`, `f/2.8`, `50 mm`, `ISO 400`, `+0.7 EV` and "—" for missing values
- [X] T037 [P] [US4] Write tests in tests/ui/test_info_panel.py: I toggles the panel; it shows the item's values (with "…" until exposure data arrives), "n of m" within the filter, mark and rating; it follows → / ←; the state survives a new window on the same store (FR-023); no exposure read happens during folder load

### Implementation for User Story 4

- [X] T038 [P] [US4] Add `ExposureInfo` to src/laica/core/models.py (data-model.md ExposureInfo.lens, ExposureInfo.focal_length_mm, ExposureInfo.f_number, ExposureInfo.exposure_time_s, ExposureInfo.iso, ExposureInfo.exposure_bias_ev)
- [X] T039 [US4] Implement `read_exposure(item, folder)` and `format_exposure(info)` in src/laica/core/metadata.py reusing the existing exifread, CR3 CMT-box and RAF readers (research H7)
- [X] T040 [US4] Add `exposure_task(item, folder)` to src/laica/imaging/decode_pool.py
- [X] T041 [US4] Request exposure data in src/laica/ui/main_window.py: an `info` job kind on the `JobScheduler` for the shown item and its ±1 neighbours (only while the panel is on), results in an in-memory LRU of 2,000 entries, delivered through `GuiBridge` (research H7)
- [X] T042 [US4] Paint the info panel in src/laica/ui/loupe_view.py (bottom-left, semi-transparent, not over the centre) from an `InfoPanelContent` view model (data-model.md InfoPanelContent); register `loupe.info` (I, L) in src/laica/ui/main_window.py, add it to the View menu, persist `loupe.info_panel` (data-model.md Preferences)
- [X] T043 [US4] Add the US4 row to `CONTRACT` in tests/ui/test_shortcut_contract.py and run T036, T037 until green

**Checkpoint**: US4 works on its own; P4 perf budget unchanged (no load-time reads).

---

## Phase 7: User Story 5 - Reopen recent folders (Priority: P3)

**Goal**: File ▸ Open Recent with up to 10 folders, availability check, and an optional reopen at
start.

**Independent Test**: Open three folders, use Open Recent with mouse and Mod+Shift+O, move a
folder away, restart with the setting on (spec US5).

### Tests for User Story 5

- [X] T044 [P] [US5] Write tests in tests/unit/test_recent.py: add moves an existing folder to the top (same `SessionStore.key`), list capped at 10, invalid JSON or entries ignored, remove and clear (data-model.md RecentFolders.path, RecentFolders.opened)
- [X] T045 [P] [US5] Write tests in tests/ui/test_qol_actions.py::test_recent*: menu lists folders most recent first; choosing one opens it; a missing folder shows the message with "Remove from list"; Mod+Shift+O pops up the menu; `startup.reopen_last` opens the last folder at start and shows the note when it is missing

### Implementation for User Story 5

- [X] T046 [P] [US5] Implement the recent-folder list (parse, add, remove, clear, serialise) in src/laica/core/recent.py (research H9; data-model.md RecentFolders.path, RecentFolders.opened)
- [X] T047 [US5] Add File ▸ Open Recent to src/laica/ui/main_window.py: built on `aboutToShow` without disk access, availability checked on a worker thread when chosen, remove/keep dialog, "Clear list", update `recent.folders` after each successful open; register `file.open_recent` (Mod+Shift+O) popping up the menu
- [X] T048 [P] [US5] Add the "Reopen last folder at start" checkbox (`startup.reopen_last`, data-model.md Preferences) to src/laica/ui/settings_dialog.py
- [X] T049 [US5] Reopen the last folder at start in src/laica/app.py when no folder is given on the command line and the setting is on; show "Last folder not available: <path>" on the empty page if missing (research H9, H12)
- [X] T050 [US5] Add the US5 row to `CONTRACT` in tests/ui/test_shortcut_contract.py and run T044, T045 until green

**Checkpoint**: US5 works on its own.

---

## Phase 8: User Story 6 - Full screen and distraction-free view (Priority: P3)

**Goal**: F (plus Ctrl+Cmd+F / F11) toggles full screen; Tab hides the status bar (and menu bar on
Windows/Linux) with toast feedback.

**Independent Test**: Toggle both in gallery and large view, mark photos while chrome is hidden,
restart (spec US6).

### Tests for User Story 6

- [X] T051 [P] [US6] Write tests in tests/ui/test_qol_actions.py::test_fullscreen*/test_chrome*: F enters and leaves full screen and restores a maximised or normal window; the platform chord also works; Tab hides the status bar (and menu bar off macOS) and does not move focus; a reject while hidden shows a toast; `view.chrome_hidden` is restored in a new window; Tab inside the finalize dialog still moves focus

### Implementation for User Story 6

- [X] T052 [US6] Register `view.fullscreen` (F, plus Ctrl+Cmd+F on macOS or F11 elsewhere) for G and L in src/laica/ui/main_window.py, remembering and restoring the previous window state (research H10)
- [X] T053 [US6] Register `view.chrome` (Tab) for G and L in src/laica/ui/main_window.py: hide/show status bar and, except on macOS, the menu bar; persist `view.chrome_hidden` (data-model.md Preferences); add both actions to the View menu
- [X] T054 [US6] Add the US6 rows to `CONTRACT` in tests/ui/test_shortcut_contract.py and run T051 until green

**Checkpoint**: US6 works on its own.

---

## Phase 9: User Story 7 - Show the file in the system file manager (Priority: P3)

**Goal**: Reveal the selected item's file and copy its path.

**Independent Test**: Select a pair, use both actions; the launcher is patched in tests, real
behaviour checked manually per platform (spec US7, quickstart Q8).

### Tests for User Story 7

- [X] T055 [P] [US7] Write tests in tests/unit/test_reveal.py with `QProcess.startDetached`, the D-Bus call and `QDesktopServices.openUrl` patched: correct program and arguments on each simulated platform, Linux fallback to opening the folder when D-Bus fails
- [X] T056 [P] [US7] Write tests in tests/ui/test_qol_actions.py::test_reveal*/test_copy_path*: the JPG of a pair (RAW of a RAW-only item) is used; the clipboard holds the absolute path; the menu label matches the platform

### Implementation for User Story 7

- [X] T057 [P] [US7] Implement `reveal(path)` and `reveal_label()` in src/laica/platform/reveal.py (research H11)
- [X] T058 [US7] Register `file.reveal` (Mod+Shift+F) and `file.copy_path` (Mod+Shift+C) for G and L in src/laica/ui/main_window.py and add them to the File menu
- [X] T059 [US7] Add the US7 rows to `CONTRACT` in tests/ui/test_shortcut_contract.py and run T055, T056 until green

**Checkpoint**: All user stories work on their own.

---

## Phase 10: Polish & Cross-Cutting Concerns

- [X] T060 [P] Check that every new action appears in the "?" sheet and the reference, and that no key has two meanings in one context (extend `test_overlay_lists_every_action` in tests/ui/test_shortcut_contract.py if needed)
- [X] T061 [P] Update README.md: new shortcuts, mouse/trackpad behaviour, platform notes (macOS menu bar, Linux reveal fallback, Magic Mouse pans)
- [X] T062 [P] Update CLAUDE.md: zoom is a float scale (`ViewerState.scale`), registry dispatch is scoped to the main window and skips text fields, `notify()` for user feedback, exposure data read on demand
- [X] T063 Run `ruff check .`, `mypy src/laica/core`, `pytest` and `pytest tests/perf -m perf` (P1–P7 plus the zoom budget, SC-007); fix regressions
- [ ] T064 Run the quickstart.md manual scenarios available on macOS and record results, open items (Windows/Linux, G1) and perf numbers in specs/002-help-zoom-qol/checklists/validation.md (automated coverage and perf recorded 2026-11-30; real trackpad checked by the user 2026-11-30; wheel mouse, Finder reveal and the Windows/Linux runs still open)

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)** → **Foundational (Phase 2)** → user stories (Phases 3–9) → **Polish (Phase 10)**.
- T004 (dispatch scoping) blocks US1's reference window; T005 blocks every story with new keys;
  T008 (`notify`) blocks US3 and US6; T006 blocks US4–US6.

### User Story Dependencies

- **US1 (P1)**: after Phase 2. No dependency on other stories.
- **US2 (P1)**: after Phase 2. Independent of US1 (the quick-start text mentions wheel zoom but
  only as text).
- **US3 (P2)**: after Phase 2.
- **US4 (P2)**: after Phase 2; touches loupe_view.py, so sequence it after US2's loupe tasks
  (T024–T026) to avoid conflicts.
- **US5, US6, US7 (P3)**: after Phase 2; independent of each other.
- All stories edit src/laica/ui/main_window.py and tests/ui/test_shortcut_contract.py, so their
  registration tasks run one after another even when the rest runs in parallel.

### Within Each User Story

- Tests first (they must fail), then `core` models and functions, then `imaging`/`platform`,
  then UI wiring, then the contract-test rows.

### Parallel Opportunities

- Phase 2: T002, T003, T006, T007 in parallel.
- US1: T009, T010, T011, T013, T015 in parallel.
- US2: T018–T021 in parallel; then T022 → T023 → T024 → T025/T026 (same file, sequential) → T027; T028 in parallel with T024–T027.
- US3–US7: each story's test tasks and its `core`/`platform` task ([P]) in parallel; different
  stories' pure modules (navigation.py, recent.py, reveal.py, metadata.py) in parallel.

## Parallel Example: User Story 2

```text
Task: "T018 Rewrite tests/unit/test_zoom.py for the scalar model"
Task: "T019 Write gesture/wheel tests in tests/ui/test_gesture_zoom.py"
Task: "T020 Extend tests/ui/test_gallery.py for pinch and Ctrl+wheel"
Task: "T021 Add the zoom perf test to tests/perf/test_budgets.py"
```

## Parallel Example: Quality-of-life pure modules

```text
Task: "T032 find_unmarked in src/laica/core/navigation.py"
Task: "T046 recent-folder list in src/laica/core/recent.py"
Task: "T057 reveal in src/laica/platform/reveal.py"
```

## Implementation Strategy

### MVP First (User Story 1)

1. Phases 1–2.
2. Phase 3 (US1): the Help menu and searchable reference.
3. Stop and validate with quickstart H1–H8.

### Incremental Delivery

1. US1 → help is discoverable.
2. US2 → gesture and wheel zoom (the other P1; together with US1 this is the user's request).
3. US3 + US4 → faster second pass and exposure info.
4. US5–US7 → convenience additions.
5. Polish: docs, full checks, validation record. Commit after each story.
