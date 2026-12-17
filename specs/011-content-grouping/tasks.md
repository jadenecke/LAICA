---
description: "Task list for feature 011: content-aware grouping"
---

# Tasks: Content-Aware Grouping

**Input**: Design documents from `/specs/011-content-grouping/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/grouping-rules.md, quickstart.md

**Tests**: Included: the contract lists test obligations (contracts/grouping-rules.md), and the
project tests every grouping rule.

**Privacy rule for this feature**: the calibration shoot is private. In every committed file,
test, tool default and commit message it is only "private shoot C" with counts and metrics: never
its path, folder name, file names or subject. Reports and caches go to a temporary folder outside
the repository and outside the photo folder (research C4).

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: US1 same scene joins, US2 clear change splits, US3 refinement while describing

---

## Phase 1: Setup

**Purpose**: Baseline before any change

- [X] T001 Record the baseline (`ruff check .`, `mypy`, `pytest`) in specs/011-content-grouping/checklists/validation.md
- [X] T002 Baseline on private shoot C with the unchanged tool: run `python -m tests.tools.grouping_report <shoot>` (and `--subjects` if its subjects are cached), output to a temporary folder; record photos, series, groups, corrections, wrong joins and kept/repairable for version 4 as "private shoot C" in specs/011-content-grouping/checklists/validation.md (catalog opened read-only, that folder only)

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: The inputs and thresholds rule 4c needs; no behaviour change yet

- [X] T003 [P] Synthetic content vectors for fixtures in tests/helpers/content_vectors.py: unit vectors with a chosen cosine to a base vector (deterministic, numpy), plus a helper building a `content` map for fixture items
- [X] T004 Add the content bars to `Thresholds` in src/laica/core/grouping.py as constants `C_SAME`, `C_ANCHOR`, `C_CHANGE`, `S_CONTENT_LOOK`, `C_GAP` and fields per data-model.md `Thresholds.c_same`, `Thresholds.c_anchor`, `Thresholds.c_change`, `Thresholds.s_content_look`, `Thresholds.c_gap`; set `GROUPING_VERSION = 5` with its comment
- [X] T005 Add `content: Mapping[str, Vec | None] | None = None` to `suggest()` in src/laica/core/grouping.py per data-model.md `Inputs.content`; per day pass it to `_segment` only when the day is content-ready (data-model.md "Day availability"), as `signs` is for rule 4b; update the docstring
- [X] T006 Test in tests/unit/test_grouping.py that `suggest(..., content=None)` and a content map for a day that is not content-ready give exactly the version 4 result on the existing fixtures (FR-009, SC-004)

**Checkpoint**: grouping still behaves as version 4; inputs are in place

---

## Phase 3: User Story 1 - Same scene, other framing, one group (Priority: P1) 🎯 MVP

**Goal**: Neighbours showing the same scene join even when their look differs (rule 4c.1)

**Independent Test**: tests/unit/test_grouping.py rule 4c.1 fixtures pass; on private shoot C the merges needed drop (report in Phase 6)

### Tests for User Story 1

- [X] T007 [P] [US1] Tests in tests/unit/test_grouping.py (with tests/helpers/content_vectors.py): same content (≥ `C_SAME`), look 0.5, 60 s apart → one group; same but look below `S_CONTENT_LOOK` → split; content drifting step by step below `C_ANCHOR` to the first photo → new group (no chaining); look anchor `S_ANCHOR` still required; gap above `C_GAP` → split; one vector `None` → that pair as version 4; stack cover stands for the stack; deterministic order

### Implementation for User Story 1

- [X] T008 [US1] Implement rule 4c.1 in `_segment` in src/laica/core/grouping.py per contracts/grouping-rules.md (content similarity by dot product of the stack covers' vectors, anchor content check, relaxed look bar, `max(hard_gap, c_gap)` only for relaxed joins)

**Checkpoint**: US1 fixtures pass; version 4 fixtures unchanged

---

## Phase 4: User Story 2 - Different things, separate groups (Priority: P1)

**Goal**: Neighbours whose content clearly changed are split, except a tight look-alike burst (rule 4c.2), combined with rule 4b

**Independent Test**: tests/unit/test_grouping.py rule 4c.2 fixtures pass; wrong joins on private shoot C do not rise (Phase 6)

### Tests for User Story 2

- [X] T009 [P] [US2] Tests in tests/unit/test_grouping.py: look 0.8, content ≤ `C_CHANGE`, 5 s apart → split; same pair 1 s apart with look ≥ `S_CHANGE_LOOK` → joined (subject leaves the frame); combinations with rule 4b signs: clear change by either splits, same subject + same content relaxes; result independent of evaluation order

### Implementation for User Story 2

- [X] T010 [US2] Implement rule 4c.2 and the combination with rule 4b in `_segment` in src/laica/core/grouping.py per contracts/grouping-rules.md §2–§3

**Checkpoint**: US1 and US2 fixtures pass

---

## Phase 5: User Story 3 - Groups improve while descriptions arrive (Priority: P2)

**Goal**: The window passes the vectors and regroups when a day becomes fully described, keeping the user's place

**Independent Test**: tests/ui/test_content_grouping.py passes with stored descriptions (models never run in UI tests)

### Tests for User Story 3

- [X] T011 [P] [US3] UI tests in tests/ui/test_content_grouping.py (stored results via `window.descriptions.store_results`, `descriptions.enabled` on): a day becomes fully described → one regroup and the groups follow rule 4c; a partly described day keeps its groups; user groups unchanged; the selected photo stays selected; descriptions off → version 4 groups

### Implementation for User Story 3

- [X] T012 [US3] Add `content_vectors()` to src/laica/ui/window/groups.py (from `self.descriptions.index.vector_of`, `unreadable` and missing files as `None`, per data-model.md `Inputs.content`; `None` when descriptions are off or not ready) and pass `content=` in `_resegment`; regenerate src/laica/ui/window/base.py with `python -m tests.tools.window_base`
- [X] T013 [US3] In src/laica/ui/descriptions.py call `self.w.request_regroup()` when a result completes a day (all its items outside user groups in `index` or `unreadable`) or leaves nothing pending (research C5); the check scans the folder's items once per finished job (cheap next to a description)

**Checkpoint**: all stories work in the window

---

## Phase 6: Calibration (supports US1, US2)

**Purpose**: Report tooling and real thresholds (FR-007, SC-001, SC-002)

- [X] T014 Add `--content` to tests/tools/grouping_report.py: load vectors read-only from `item_description` (current `MODEL_ID`, matching signatures) for the folder, compare version 4 and version 5 (corrections, wrong joins, kept/repairable, which rule decided each wrong join / split); test in tests/unit/test_grouping_report.py with a synthetic catalog
- [X] T015 Add `--describe-cache <file>` to tests/tools/grouping_report.py: describe photos without a stored vector with `laica.imaging.description_models` and cache them in the given file (refuse a path inside the repository or the photo folder); no default path
- [X] T016 Extend `--sweep` in tests/tools/grouping_report.py with `--content` over `c_same`, `c_anchor`, `c_change`, `s_content_look`, `c_gap` (data-model.md `Thresholds.*`), listing the best settings and their neighbourhood (plateau, research C4)
- [X] T017 Calibrate on private shoot C (outputs and cache in a temporary folder), check `testdata/mixed` as regression, set the constants in src/laica/core/grouping.py and the table in specs/011-content-grouping/contracts/grouping-rules.md; record version 4 vs. version 5 and the chosen values as "private shoot C" in specs/011-content-grouping/checklists/validation.md; update the tests from T007/T009 if a boundary value moved

---

## Phase 7: Polish & Cross-Cutting Concerns

- [X] T018 [P] Perf budget in tests/perf/test_budgets.py: `suggest` with content for 1,000 synthetic photos < 0.5 s (SC-003)
- [X] T019 [P] Docs: pointer to version 5 in specs/003-photo-groups/contracts/grouping-rules.md; CLAUDE.md feature list and rule 4c line; README.md; grouping text in src/laica/ui/help_content.py if it explains how groups are made
- [ ] T020 Run `ruff check .`, `mypy`, `pytest`, the opt-in `samples` tests and the quickstart walkthrough G1–G4 on a copy of `testdata/mixed`; record in specs/011-content-grouping/checklists/validation.md
- [X] T021 Privacy check before each commit: search the diff, the new files and the commit message for the shoot's path, folder name, file names and subject (`git diff main --stat`, `git grep`), and confirm no report or cache file is inside the repository

---

## Phase 8: Follow-up — vectors first (research C9)

- [X] T022 Two passes in src/laica/ui/descriptions.py and src/laica/imaging/decode_pool.py (`part` "vector" / "caption" / "all"), vector-only rows `VECTOR_MODEL_ID` and `DescriptionIndex.captioned` / `set_caption` in src/laica/core/descriptions.py; content names wait for every member's sentence
- [X] T023 Tests: tests/ui/test_text_search.py (vectors of all photos first, then sentences; a folder with vectors only continues), tests/unit/test_descriptions_store.py, tests/unit/test_descriptions.py; perf: vector pass ≤ a third of a full description (tests/perf/test_budgets.py)

## Dependencies & Execution Order

- Phase 1 → Phase 2 → US1 (Phase 3) → US2 (Phase 4) → Calibration (Phase 6) → Polish (Phase 7).
- US1 and US2 both edit `_segment` in src/laica/core/grouping.py: implement in order; their test
  tasks (T007, T009) can be written in parallel.
- US3 (Phase 5) needs only Phase 2 (`suggest(content=)`); it can run in parallel with US1/US2.
- T014–T016 need T005; T017 needs T008, T010 and T014–T016.

## Parallel Example

```text
After T005:  T007 (US1 tests) ‖ T009 (US2 tests) ‖ T011 (US3 tests) ‖ T014 (report --content)
After T017:  T018 (perf) ‖ T019 (docs)
```

## Implementation Strategy

1. **MVP**: Phases 1–3 (rule 4c.1 joins same-scene frames, the most frequent correction) with
   provisional thresholds.
2. Add US2 (splits on clear changes), then US3 (live refinement in the window).
3. Calibrate on private shoot C (Phase 6); keep thresholds only if SC-001 and SC-002 hold;
   otherwise keep version 4 behaviour for the failing rule part (its bar set so it never fires)
   and record why.
4. Re-check when the user provides a shoot of another style.
