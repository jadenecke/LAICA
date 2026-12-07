---

description: "Task list for feature 008: cleanup and polish"
---

# Tasks: Cleanup and Polish

**Input**: Design documents from `/specs/008-cleanup-polish/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md),
[data-model.md](data-model.md), [contracts/](contracts/), [quickstart.md](quickstart.md)

**Tests**: Included. The spec asks for a test or measured budget per fix, a help/key check, and
an unchanged test suite as the guard for the cleanup (SC-006).

**Organization**: by user story.

| Story | Priority | Scope |
|-------|----------|-------|
| US1 | P1 | Small defects |
| US1b | P1 | View and filter items in the status bar |
| US2 | P1 | Texts |
| US3 | P2 | Maintainability: window split, type checks, leftovers |
| US4 | P2 | Speed budgets |

US3's window split goes **after** US1 / US1b, so those edits land in the old file once and are
then moved.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: user story from spec.md (US1, US1b, US2, US3, US4)

---

## Phase 1: Setup

- [X] T001 Record the baseline on branch `008-cleanup-polish` in specs/008-cleanup-polish/checklists/validation.md:
  - `ruff check .`, `mypy src/laica/core`, and `mypy src/laica` (expect 100 findings, listed per file);
  - `pytest`;
  - `wc -l src/laica/ui/main_window.py`;
  - `git branch --merged main`.

---

## Phase 2: Foundational

- [X] T002 Reproduce the flaky `tests/ui/test_shortcut_reference.py::test_active_context_first` (research R4). Run the whole `tests/ui` 5× and the module 20×, and note the failure rate and its cause in specs/008-cleanup-polish/checklists/validation.md. A reliable suite is the guard for every later step.
- [X] T003 Fix the cause found in T002 (the context the shortcut reference reads, or the test's wait for the active window) in src/laica/ui/shortcut_reference.py and/or tests/ui/test_shortcut_reference.py. Do not delete the test. Then run `tests/ui` 5× without a failure.

**Checkpoint**: the test suite is reliable.

---

## Phase 3: User Story 1 - Small defects are fixed (Priority: P1) 🎯 MVP

**Goal**: finishing culling with nothing rejected; histogram grid lines; fast first large-view steps.

**Independent Test**: spec US1 scenarios 1–5.

- [X] T004 [P] [US1] Write tests in tests/ui/test_finalize_dialog.py (research R6):
  - with no rejected photo, the summary says nothing will be removed and the confirm button reads "Finish culling" and is enabled;
  - `Mod+Enter` accepts with an empty result and the trash fake receives no call;
  - with rejected photos, the button and flow are unchanged;
  - with open suggestions, the undecided line is still shown.
- [X] T005 [US1] Implement "Finish culling" in src/laica/ui/finalize_dialog.py for an empty plan: the label, a non-danger style, enabled; `confirm()` accepts with an empty result without calling the trash (data-model.md "Finalize with an empty removal plan").
- [X] T006 [P] [US1] Write tests in tests/ui/test_finalize.py (create the file if needed):
  - after finishing with nothing rejected, the window shows "Culling finished — nothing removed" and asks "Export the kept photos now?";
  - Yes opens the export overview (`open_export`), No returns to the gallery;
  - `apply_finalize_result` is not called;
  - files are untouched.
- [X] T007 [US1] Implement the finish flow in src/laica/ui/main_window.py `open_finalize`: for an empty result, skip `apply_finalize_result`, notify, ask the export question (Enter = Yes, Esc = No; a test override like `_find_override`), and on Yes call `open_export()`. Relabel `finalize.confirm` text where shown (contracts/keyboard-shortcuts.md).
- [X] T008 [P] [US1] Write a pixel test in tests/ui/test_histogram.py: inside a filled colour area, the quarter-line columns differ from their neighbours (research R5).
- [X] T009 [US1] Draw the quarter lines after the colour areas (semi-transparent, before the brightness line) in src/laica/ui/histogram.py.
- [X] T010 [US1] Prefetch first (research R3). When the metadata settles while the large view is open, queue the similarity descriptors only once the large view's current photo and its ±1 neighbours are delivered, in src/laica/ui/main_window.py (`start_grouping` / `queue_descriptors`). Add a UI test in tests/ui/test_loupe.py that the descriptors wait for the large view's previews and start right after.
- [X] T011 [US1] Change the P2 / P6 budget helper `_next_timings` in tests/perf/test_budgets.py to wait until the neighbours' previews are delivered to the window (in `screen_cache` / `full_cache`), not only until the job queue is idle (research R3, "when prefetched"). Then run P2 / P6 3× and record the results in specs/008-cleanup-polish/checklists/validation.md.

**Checkpoint**: US1 works on its own.

---

## Phase 4: User Story 1b - Folder-wide information in the status bar (Priority: P1)

**Goal**: view mode, thumbnail size and active filters live in the status bar; the sidebar is photo-only.

**Independent Test**: spec US1b scenarios 1–4.

- [X] T012 [P] [US1b] Write tests in tests/ui/test_status_items.py (contracts/status-bar.md):
  - the view item text for gallery, group gallery, large view (fit / zoom) and compare;
  - the thumbnail size after `Plus` / `Minus`;
  - the filter item text for marks, rating, type, suggested and person / object filters, and "All" when none;
  - `Mod+Shift+V` / `Mod+Shift+K` open the boxes, a chip in the filter box changes the gallery, "Clear all" clears;
  - the size slider in the view box changes the thumbnail size;
  - the sidebar has no Filter or View section.
- [X] T013 [US1b] Add the view and filter items with their boxes to `StatusPanel` in src/laica/ui/status_items.py (texts and contents per contracts/status-bar.md; reuse `StatusPopup`; one box open at a time). Move the filter chips and the size slider widgets here from the sidebar, keeping their signals.
- [X] T014 [US1b] Remove the Filter and View sections from src/laica/ui/sidebar.py. Stored heights for missing titles in `view.sidebar_layout` are ignored and dropped on the next save (data-model.md "Preference view.sidebar_layout").
- [X] T015 [US1b] Wire the window in src/laica/ui/main_window.py:
  - register `status.view` (`Mod+Shift+V`) and `status.filters` (`Mod+Shift+K`) in G and L;
  - feed the items wherever the sidebar View / Filter sections were updated (`update_sidebar_view`, `_apply_filter`, zoom changes, thumbnail size);
  - connect the chips and slider signals to the existing actions.
- [X] T016 [P] [US1b] Add the new rows of contracts/keyboard-shortcuts.md to tests/ui/test_shortcut_contract.py. Update existing UI tests that used `sidebar.filter_chips` / the sidebar slider to the new place, without changing what they check.

**Checkpoint**: all P1 user-facing work done.

---

## Phase 5: User Story 2 - What the user reads is correct and consistent (Priority: P1)

**Goal**: README, Quick Start, About and labels describe 001–007 with one term per concept.

**Independent Test**: spec US2 scenarios 1–3; the help/key test.

- [X] T017 [P] [US2] Write a test in tests/ui/test_help.py: every `{key:…}` in the Quick Start resolves (existing), and every action title or key listed in README.md's key tables exists in the registry with that key (research R9).
- [X] T018 [US2] Rewrite README.md to cover features 001–007:
  - suggested rejects and the sharpness mask;
  - subjects and objects, and find / filter by object;
  - GPU use (Core ML; DirectML / CUDA optional);
  - the status bar (folder, progress, background work, view, filter);
  - Finish culling.
  Keep the guarantees accurate.
- [X] T019 [US2] Review src/laica/ui/help_content.py (Quick Start, About) and the action titles in src/laica/ui/main_window.py for one term per concept: "Suggested to remove", "subject", "objects", "background work", "large view", "comparison", "Finish culling". Document the terms in a short glossary at the end of README.md.

**Checkpoint**: texts consistent.

---

## Phase 6: User Story 3 - The program is easier to maintain (Priority: P2)

**Goal**: window split, whole-program type checks, no leftovers. Behaviour unchanged.

**Independent Test**: SC-003, SC-004, SC-006: the full suite passes unchanged after every step.

- [X] T020 [US3] Create src/laica/ui/window/__init__.py and src/laica/ui/window/base.py with `WindowBase` declaring the shared attributes for the type checker (research R1).
- [X] T021 [US3] Move the sections into mixins in this order, running `pytest tests/ui` after each and committing each:
  1. src/laica/ui/window/people.py (people);
  2. src/laica/ui/window/analysis.py (suggestions, subjects, background work, job results, sharpness mask);
  3. src/laica/ui/window/stacks.py;
  4. src/laica/ui/window/groups.py (photo groups, correcting groups, group gallery, comparison entry, right-click menu);
  5. src/laica/ui/window/viewer.py (large view, zoom, full RAW, thumbnails / previews);
  6. src/laica/ui/window/decisions.py (decisions, filters, sorting, finalize, export, selection);
  7. src/laica/ui/window/folder.py (opening, metadata pass, rescans, restore, recent folders, starting over);
  8. src/laica/ui/window/sidebar.py (sidebar updates).
  `MainWindow` in src/laica/ui/main_window.py inherits them; no method is renamed.
- [X] T022 [US3] Check SC-004 (`wc -l src/laica/ui/main_window.py src/laica/ui/window/*.py`, each ≤ ~1,500 lines), and that the full suite and the shortcut contract pass without changed expectations (SC-006).
- [X] T023 [US3] Switch the type checks to the whole program (`packages = ["laica"]` in pyproject.toml). Fix all findings across src/laica (research R2). A `# type: ignore[code]` is allowed only with a reason, for PySide stub gaps.
- [X] T024 [P] [US3] Remove dead code: unused functions, attributes and imports across src/laica, found with ruff, mypy and a reference search. Mark `EXAMPLES_STORE_ALL` in src/laica/core/faces.py as temporary until finalization (FR-010).
- [X] T025 [US3] Delete local branches merged into `main` (`git branch --merged main`, except `main` and `008-cleanup-polish`). Push nothing.
- [X] T026 [US3] Rewrite CLAUDE.md's Architecture section for the new `ui/window/` structure, the status bar items, finishing culling and whole-program type checks. Keep "Rules that are easy to break" accurate.

**Checkpoint**: maintainability goals met; behaviour unchanged.

---

## Phase 7: User Story 4 - Speed budgets give a reliable picture (Priority: P2)

**Goal**: repeatable budget results; exceptions documented.

**Independent Test**: SC-002.

- [X] T027 [US4] Run `pytest tests/perf -m perf` 3× with the analysis off. Every budget must pass every time. Fix regressions caused by this feature. Record the results in specs/008-cleanup-polish/checklists/validation.md.
- [X] T028 [US4] Run it once with `LAICA_PERF_SUBJECTS=1`. In specs/008-cleanup-polish/checklists/validation.md, list each remaining overrun with its reason as an accepted exception.

---

## Phase 8: Polish & Cross-Cutting Concerns

- [X] T029 Run the full suite 10× in a row without a failure (SC-001). Run `ruff check .` and `mypy` (0 findings, SC-003). Record the results in specs/008-cleanup-polish/checklists/validation.md.
- [X] T030 Walk through quickstart.md W1–W6 with the user. Tick the tasks. (Skipped by the user, merged on request; see checklists/validation.md.)

---

## Dependencies & Execution Order

| Phase | Tasks | Depends on |
|-------|-------|------------|
| Setup | T001 | — |
| Foundational | T002 → T003 | Setup; blocks everything (a flaky suite cannot guard the cleanup) |
| US1 | T004 → T005, T006 → T007, T008 → T009, T010 → T011 | Foundational |
| US1b | T012 → T013 → T014 → T015 → T016 | Foundational; independent of US1 |
| US2 | T017 → T018 → T019 | US1 / US1b (texts describe their result) |
| US3 | T020 → T021 → T022 → T023; T024, T025, T026 after T021 | US1, US1b, US2 (they edit main_window.py first) |
| US4 | T027 → T028 | US1 (T010 / T011), US3 (behaviour settled) |
| Polish | T029 → T030 | everything |

## Parallel Examples

- **US1**: T004, T006 and T008 (tests in three files) at once; T009 (histogram.py) beside T005 (finalize_dialog.py).
- **US1b**: T012 beside T016 once the item names are fixed.
- **US3**: T024 (dead code) and T025 (branches) beside T026 (notes) after T021.

## Implementation Strategy

1. **MVP = Foundational + US1**: the user's finalize issue fixed, histogram lines back, fast first steps.
2. **Add US1b**: the status bar (the user's second request).
3. **Add US2**: texts.
4. **Add US3**: the split comes last among the code changes, one area per commit, with the suite as the guard. Then types, leftovers, notes.
5. **Add US4**, then the 10× suite run and the walkthrough.

Commit after each task or area on `008-cleanup-polish`. Merge to `main` only when the user asks.
