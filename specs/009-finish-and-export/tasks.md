---

description: "Task list for feature 009: finish and export"
---

# Tasks: Finish and Export

**Input**: Design documents from `/specs/009-finish-and-export/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md),
[data-model.md](data-model.md), [contracts/](contracts/), [quickstart.md](quickstart.md)

**Tests**: Included. File moves and removals are safety-critical (constitution III), and the
project's contract tests mirror the key tables.

**Organization**: by user story.

| Story | Priority | Scope |
|-------|----------|-------|
| US1 | P1 | Finish a shoot in one step |
| US2 | P1 | Finish one group |
| US3 | P2 | Date + number names |
| US4 | P2 | Auto-advance skips decided photos |
| US5 | P3 | Per-photo zoom in the comparison |

US4 and US5 do not depend on US1–US3 and can be done in any order.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: user story from spec.md

---

## Phase 1: Setup

- [X] T001 Record the baseline on branch `009-finish-and-export` in
  specs/009-finish-and-export/checklists/validation.md:
  - `ruff check .`, `mypy`, `pytest` (counts);
  - the list of existing finalize / export tests that the new overview must keep passing in
    spirit: tests/ui/test_finalize_dialog.py, tests/ui/test_finalize.py,
    tests/ui/test_export_dialog.py, tests/unit/test_export*.py, tests/unit/test_finalize_*.py.

---

## Phase 2: Foundational (blocks US1, US2, US3)

- [X] T002 Add a scope filter to the planners; no behaviour change without it:
  - `plan_export(..., keys: frozenset[str] | None = None)` in src/laica/core/export.py;
  - `plan_removal(..., keys: frozenset[str] | None = None)` in src/laica/core/finalize.py;
  - `None` = today's behaviour; otherwise only those items are planned, and
    `ExportPlan.unmarked_count` counts only unmarked items in `keys`.
- [X] T003 [P] Unit tests for the scope filter in tests/unit/test_export.py and
  tests/unit/test_finalize_plan.py:
  - a two-group session planned with one group's keys contains only that group;
  - `None` gives today's plans.
- [X] T004 Create src/laica/core/finish.py (no Qt; research R1, R3):
  - `FinishScope` (data-model.md FinishScope.group_id, FinishScope.keys) with
    `FinishScope.whole(session)` and `FinishScope.group(session, grouping, group_id, stacks)`;
    the group scope adds the other frames of closed stacks; `undecided(session)` lists keys whose
    mark is NONE.
  - `FinishPlan` (data-model.md FinishPlan.id, FinishPlan.scope, FinishPlan.export,
    FinishPlan.removal, FinishPlan.unmarked_keys, FinishPlan.prefix) with `is_empty`,
    `photo_count`, `trash_count`, `total_bytes`.
  - `plan_finish(session, grouping, scope, target, *, export_on, trash_on, prefix, names, unticked,
    stacks, stack_names)`: calls `plan_export` / `plan_removal` with `keys=scope.keys`; a part
    that is off or empty is `None`. A group scope with undecided keys raises
    `UndecidedPhotosError(count, first_key)`.
  - `FinishConfirmation` (data-model.md FinishConfirmation), same token pattern as
    `ExportConfirmation`.
  - `FinishResult` (data-model.md FinishResult.export, FinishResult.removal,
    FinishResult.cancelled).
  - `execute(plan, confirmation, trash, *, progress, cancelled, ask_permanent)`:
    - checks the confirmation;
    - runs `export.execute` with `ExportConfirmation.from_user(plan.export)`;
    - unless cancelled, runs `finalize.execute` with `RemovalConfirmation.from_user(plan.removal)`;
    - progress counts both parts.
  - `finish.py` must not import `os`/`shutil` file operations or `platform.fs_move`.
- [X] T005 [P] Keep the removal isolation intact: extend tests/unit/test_removal_isolation.py so
  that `core/finish.py` is checked like any other module (it must not call file move / remove
  APIs).
- [X] T006 [P] Unit tests in tests/unit/test_finish.py (synthetic RAW fixtures, tmp folders only):
  - kept → target, rejected → fake trash, unmarked untouched;
  - a part switched off is `None` and not run;
  - an empty plan raises nothing and does nothing;
  - a wrong confirmation raises `ConfirmationMismatchError`;
  - a cancel during the export skips the Trash part (`FinishResult.removal is None`);
  - one failed photo in the export does not stop the Trash part;
  - a group scope with an undecided photo raises `UndecidedPhotosError`;
  - a closed stack's hidden frames are in a group scope.

**Checkpoint**: core finish works and is tested; no UI change yet.

---

## Phase 3: User Story 1 — Finish a shoot in one step (P1) 🎯 MVP

**Goal**: one overview, one confirmation, export + Trash; unmarked photos stay.

**Independent test**: quickstart W1, W2; tests/ui/test_finish_dialog.py.

- [X] T007 [US1] Move the body of `ExportDialog` into `ExportPanel(QWidget)` in
  src/laica/ui/export_panel.py:
  - target field + Choose…, problems line, folder tree with inline rename (F2), unmarked line;
  - signals `changed` (plan inputs changed) and `problems_changed`;
  - API: `names()`, `target`, `set_target()`, `choose_target()`, `rename_current()`,
    `show(plan)`;
  - expanding a folder lists each photo's final file names (contracts/finish-overview.md
    Layout 2).
- [X] T008 [US1] Move the body of `FinalizeDialog` into `RemovalPanel(QWidget)` in
  src/laica/ui/removal_panel.py:
  - file tree with ticks, take out, totals, history listener, "Review open suggestions";
  - API: `unticked()`, `toggle_current()`, `take_out_current()`, `show(plan)`.
- [X] T009 [US1] Create `FinishDialog(QDialog)` in src/laica/ui/finish_dialog.py, context F
  (`shortcut_context = F`), laid out as contracts/finish-overview.md Layout 1–6:
  - switches for the export / Trash parts, stored in the preferences `finish.export_on` /
    `finish.trash_on` (data-model.md Preferences);
  - "Stay in the shoot folder" line with Show unmarked;
  - one confirmation tick box with the combined text;
  - Finish / Cancel;
  - `replan()` builds a new `FinishPlan` on every change, off the GUI thread when the session
    has more than 500 photos (plan.md Performance Goals);
  - `focus_part("export" | "trash")`.
- [X] T010 [US1] Run and summary in src/laica/ui/finish_dialog.py (contracts/finish-overview.md
  Running):
  - `confirm()` runs `finish.execute` on a worker through `GuiBridge`, with one progress bar and
    `Esc` = cancel between photos;
  - the permanent-deletion question works as in today's finalize (`_ask_permanent` moved here);
  - the summary lists exported / trashed / skipped / failed / stayed;
  - Show export folder and Close;
  - attributes `finish_result`, `plan`; `suppress_result_dialog` for tests.
- [X] T011 [US1] Window integration in src/laica/ui/window/decisions.py and
  src/laica/ui/window/groups.py:
  - `open_finish(scope=None, focus="trash")` replaces `open_finalize` and `open_export`;
  - after the run: `store.apply_export_result`, then `store.apply_finalize_result`, rescan,
    refresh counts and groups, focus the main view;
  - remove `_offer_export` and the feature-008 "Finish culling → offer export" path;
  - keep `open_finalize` / `open_export` as thin aliases only if tests or menus still call them.
- [X] T012 [US1] Actions in src/laica/ui/main_window.py (contracts/keyboard-shortcuts.md):
  - `cull.finalize` (Mod+Enter) → `open_finish(focus="trash")`;
  - `file.export` (Mod+E) → `open_finish(focus="export")`;
  - in F: `finalize.confirm`, `finish.export_toggle` (Alt+E), `finish.trash_toggle` (Alt+T),
    `finish.choose_target` (Mod+O), `finish.rename` (F2), `finish.show_unmarked` (Mod+U), with
    the unchanged F keys;
  - remove context E and the `export.*` actions;
  - drop stored custom bindings for removed ids with a one-time note
    (`ActionRegistry.apply_overrides`).
- [X] T013 [US1] Delete src/laica/ui/export_dialog.py and src/laica/ui/finalize_dialog.py once
  nothing imports them. Regenerate src/laica/ui/window/base.py with
  `python -m tests.tools.window_base`.
- [X] T014 [P] [US1] UI tests in tests/ui/test_finish_dialog.py, porting the relevant cases of
  tests/ui/test_finalize_dialog.py, tests/ui/test_finalize.py and tests/ui/test_export_dialog.py,
  then removing those files:
  - three sections shown with the right counts;
  - confirm moves kept / trashes rejected / leaves unmarked;
  - cancel changes 0 files;
  - nothing rejected → export only; nothing kept → Trash only; both empty → "Nothing to do",
    Finish disabled;
  - `Alt+E` / `Alt+T` switch the parts, `Space` / `U` work in the Trash part, F2 renames a
    folder and its group;
  - the target inside the source is refused;
  - the summary text.
- [X] T015 [US1] Update tests/ui/test_shortcut_contract.py with the 009 rows of
  contracts/keyboard-shortcuts.md (changed, new, moved, removed).

**Checkpoint**: MVP — the whole folder finishes in one step.

---

## Phase 4: User Story 2 — Finish one group (P1)

**Goal**: finish a fully decided group on its own.

**Independent test**: quickstart W3; tests/ui/test_finish_group.py.

- [X] T016 [US2] `finish_group()` in src/laica/ui/window/groups.py:
  - the current photo's group (in the comparison: the compared group);
  - with undecided photos: `notify("N photos of this group are still undecided")` and select the
    first one (catches `UndecidedPhotosError`);
  - otherwise `open_finish(FinishScope.group(...), focus="export")`;
  - the title "Finish group “<name>”"; no "stay" line for a group scope.
- [X] T017 [US2] Register `cull.finish_group` (Mod+Shift+Enter; G, L, C) in
  src/laica/ui/main_window.py, add it to the Group menu and to the gallery right-click menu
  (disabled with undecided photos). Add the row to tests/ui/test_shortcut_contract.py.
- [X] T018 [US2] After a group finish, in src/laica/ui/window/groups.py:
  - the group disappears when empty;
  - the comparison closes if it showed that group;
  - the selection goes to the first photo of the next group.
- [X] T019 [P] [US2] UI tests in tests/ui/test_finish_group.py:
  - only the group's photos are handled; the other group is unchanged;
  - an undecided group does not open the overview, gives the message and selects the photo;
  - a closed stack's frames count;
  - finishing a second group into the same target adds to existing folders.

---

## Phase 5: User Story 3 — Date + number names (P2)

**Goal**: exported files are named `YYYY-MM-DD_NNNN_<original>` (contracts/export-names.md).

**Independent test**: quickstart W4; tests/unit/test_export_names.py.

- [X] T020 [US3] In src/laica/core/export.py:
  - `plan_export(..., prefix: bool = False)` fills data-model.md ExportPlan.prefix,
    ExportPlan.first_number and ExportEntry.number;
  - `highest_number(target)` scans the target and two folder levels below it for
    `^\d{4}-\d{2}-\d{2}_(\d{4,})_` with `os.scandir`, read only;
  - numbers are given in capture order (`Item.capture_time`, then file name) across the whole
    plan, before the folder / clash logic;
  - `target_names` become `<date>_<number>_<name>`, with the date from `capture_time`
    (the fallback is already the file time);
  - the existing ` (n)` clash rule applies to the prefixed names.
- [X] T021 [US3] Pass `prefix` from `plan_finish` (src/laica/core/finish.py) and add the switch
  "Add date and number to file names" (Alt+N, `finish.prefix_toggle`) to
  src/laica/ui/finish_dialog.py, stored in the preference `finish.prefix` (data-model.md
  Preferences); the export panel shows the final names.
- [X] T022 [P] [US3] Unit tests in tests/unit/test_export_names.py:
  - JPG + RAW + `.xmp` share one prefix;
  - capture order across two days with one running number (no restart);
  - continuation after the highest number in the target, including group and stack
    sub-folders;
  - five-digit numbers after 9999;
  - a missing capture date uses the file time;
  - a foreign clashing file gets ` (2)`;
  - `prefix=False` keeps today's names;
  - files in the source are never renamed.
- [X] T023 [P] [US3] Update the export layout notes in the overview's "How it works" text
  (src/laica/ui/export_panel.py) to mention the prefix.

---

## Phase 6: User Story 4 — Auto-advance skips decided photos (P2)

**Goal**: after Keep / Reject, go to the next undecided photo (research R6).

**Independent test**: quickstart W5; tests/ui/test_auto_advance.py.

- [X] T024 [P] [US4] Add `next_undecided(marks, start) -> int | None` to
  src/laica/core/navigation.py (forward, wrapping, never `start` itself), with tests in
  tests/unit/test_navigation.py.
- [X] T025 [US4] Use it in `after_decision` in src/laica/ui/window/decisions.py:
  - gallery and group gallery: the marks in proxy order (a closed stack's tile is decided when
    all frames are), select the found row;
  - large view: show the found row instead of `loupe_step(+1)`;
  - "Suggested to remove": only among the section rows (`_next_in_section` in
    src/laica/ui/window/analysis.py);
  - `None` → `notify("All photos are decided")` and stay;
  - rating never advances; the group-reject path is unchanged.
- [X] T026 [P] [US4] UI tests in tests/ui/test_auto_advance.py:
  - skips kept and rejected photos;
  - stars do not count;
  - wraps to an earlier undecided photo;
  - "All photos are decided";
  - large view;
  - off = no move;
  - with an active filter, only shown rows count.

---

## Phase 7: User Story 5 — Per-photo zoom in the comparison (P3)

**Goal**: each photo zooms on its own; Link zoom brings back the shared zoom
(contracts/comparison-zoom.md).

**Independent test**: quickstart W6; tests/ui/test_compare_zoom.py.

- [X] T027 [US5] In src/laica/ui/compare_view.py:
  - replace `ComparisonSession.view` with data-model.md ComparisonSession.views and
    ComparisonSession.linked;
  - `_tile_state` uses the tile's own state, or the focused key's state when linked;
  - `zoom_at`, pan, double-click act on the tile under the pointer; `set_scale` / `step_zoom` /
    `toggle_zoom` act on the focused tile;
  - `set_linked(on)` copies the focused state to all when switched on;
  - a candidate without an entry is at fit;
  - update the module docstring.
- [X] T028 [US5] Register `compare.link_zoom` (L, C) and a menu entry in
  src/laica/ui/main_window.py, with the preference `compare.link_zoom` (data-model.md
  Preferences) loaded when a comparison starts. The zoom actions' labels read "(focused
  photo)". Add the rows to tests/ui/test_shortcut_contract.py.
- [X] T029 [US5] Fix the other users of `session.view` (sharpness mask, frames overlay,
  prefetch of full previews for zoomed tiles) in src/laica/ui/window/groups.py and
  src/laica/ui/window/viewer.py.
- [X] T030 [P] [US5] UI tests in tests/ui/test_compare_zoom.py, plus updates of
  tests/ui/test_compare.py where they assumed the shared zoom:
  - wheel / pinch / double-click zoom only the tile under the pointer;
  - drag pans one tile;
  - keys zoom the focused tile;
  - `L` links (all take the focused state) and unlinks;
  - the preference is remembered;
  - a slid-in photo starts at fit.

---

## Phase 8: Polish & cross-cutting

- [ ] T031 [P] Quick Start and About in src/laica/ui/help_content.py:
  - Finish (`{key:cull.finalize}`, `{key:file.export}`), Finish this group
    (`{key:cull.finish_group}`), the name prefix, auto-advance to undecided photos, Link zoom
    (`{key:compare.link_zoom}`);
  - remove the "Finish culling → export" text;
  - tests/ui/test_help.py must pass.
- [ ] T032 [P] Update README.md (features list, key table, glossary "Finish") and CLAUDE.md:
  - features 009;
  - `core/finish.py`, the panels, the retired context E;
  - the auto-advance rule, the comparison zoom;
  - remove the feature-008 "Finish culling" rule.
- [ ] T033 Performance in tests/perf/test_budgets.py:
  - add "009 finish overview, 1,000 photos" (plan built, ≤ 1 s);
  - add "009 comparison zoom one tile p95";
  - run the perf suite with the analysis off; key → mark must stay within budget.

  Record the results in specs/009-finish-and-export/checklists/validation.md.
- [ ] T034 Full checks: `ruff check .`, `mypy` (0 findings), `pytest` three times in a row
  clean. Record the results in specs/009-finish-and-export/checklists/validation.md.
- [ ] T035 Walk through quickstart.md W1–W6 with the user (on a copy of testdata only). Record
  the outcome and tick the tasks.

---

## Dependencies

| Phase | Needs | Unblocks |
|-------|-------|----------|
| Setup | — | everything |
| Foundational (T002–T006) | Setup | US1, US2, US3 |
| US1 (T007–T015) | Foundational | US2, US3 (UI parts) |
| US2 (T016–T019) | US1 | — |
| US3 (T020–T023) | Foundational; T021 needs T009 | — |
| US4 (T024–T026) | Setup | — |
| US5 (T027–T030) | Setup | — |
| Polish | all stories | — |

Within US1: T007 and T008 → T009 → T010 → T011 → T012 → T013; T014 and T015 after T012.

## Parallel examples

- Foundational: T003, T005 and T006 together, after T002 and T004.
- US1: T007 and T008 touch different files, so they can run together.
- Separate stories: US4 (T024–T026) and US5 (T027–T030) can run alongside US1.
- US3: T020 and T022 together; T023 once T007 is done.
- Polish: T031 and T032 together.

## Implementation strategy

1. **MVP**: Setup → Foundational → US1. The whole folder finishes in one step. Demo with W1/W2.
2. Then US2 (per-group finish) and US3 (names). Together with US1 this is everything the user
   asked for around finishing.
3. US4 and US5 are small and independent; they can land at any point.
4. Polish: help texts, docs, perf, full checks, walkthrough.
