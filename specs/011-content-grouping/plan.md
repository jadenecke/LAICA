# Implementation Plan: Content-Aware Grouping

**Branch**: `011-content-grouping` | **Date**: 2026-12-16 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/011-content-grouping/spec.md`

## Summary

Group suggestions (feature 003, refined by subjects in 007) use the content vectors that feature
010 stores for every photo. A new rule 4c joins neighbours that show the same scene in another
framing (content ≥ `C_SAME`, still matching the group's first photo) and separates neighbours whose
content clearly changed (≤ `C_CHANGE`), with the same burst exception as rule 4b. A day uses it
only once all its photos are described; without descriptions grouping is exactly version 4.
Thresholds are provisional from `testdata/mixed` and are calibrated by the user with
`grouping_report --content [--sweep]` on their labelled shoots ([research](research.md)).

## Technical Context

**Language/Version**: Python 3.12

**Primary Dependencies**: PySide6 (window), numpy (vectors); no new dependency, no new model

**Storage**: none new: reads `item_description` (feature 010, schema v7)

**Testing**: pytest (unit fixtures with synthetic vectors, UI tests with stored results, perf
budget), `tests/tools/grouping_report.py` for real shoots

**Target Platform**: macOS, Windows, Linux desktop

**Project Type**: desktop app

**Performance Goals**: suggest with content for 1,000 photos < 0.5 s off the GUI thread (SC-003);
browsing budgets unchanged

**Constraints**: deterministic; version 4 result when `content` is absent (SC-004); user groups
never changed; Claude calibrates only on `testdata/`

**Scale/Scope**: shoots of up to a few thousand photos per folder; ~6 source files touched

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Check | Status |
|-----------|-------|--------|
| I. Strictly Local | Uses vectors already computed locally; no network, no new model | ✅ |
| II. Suggest, Never Decide | Only suggested groups change; user groups, marks, ratings and files never (FR-005) | ✅ |
| III. No Silent Deletion | No file operation | ✅ |
| IV. Fast and Responsive | `suggest` stays on a worker thread; two dot products per pair (≈ 4 ms / 1,000 photos); regroup only when a day becomes fully described, debounced; selection kept (FR-010) | ✅ |
| V. CPU-First | Pure numpy on the CPU | ✅ |
| VI. Stack-Aware | Stack covers stand for stacks; no boundary inside a stack | ✅ |
| VII. Keyboard-First | No new user action; no shortcut change | ✅ |
| VIII. Portability | Pure Python/numpy | ✅ |
| IX. Minimal Design | No new UI; groups simply fit better | ✅ |

**Post-design re-check (after Phase 1)**: unchanged; all gates pass. No Complexity Tracking entries.

## Design

- `core/grouping.py`: `Thresholds` gains `c_same`, `c_anchor`, `c_change`, `s_content_look`,
  `c_gap` (constants `C_SAME` …); `suggest(..., content=None)`; `_segment` evaluates rule 4c
  after rules 4 / 4b ([contract](contracts/grouping-rules.md)); content used per day only when
  the day is content-ready (like `signs`); `HARD_GAP` check becomes `max(hard_gap, c_gap)` for
  relaxed content joins only; `GROUPING_VERSION = 5`.
- `ui/window/groups.py`: `_resegment` passes `content=self.content_vectors()`; new
  `content_vectors()` builds `{key: vector | None}` from `self.descriptions` (index + unreadable,
  missing files as `None`), `None` when descriptions are off or not ready.
- `ui/descriptions.py`: after `_take`, if a day just became fully described (or nothing is
  pending), call `w.request_regroup()` (research C5); per-day counts kept cheaply.
- `tests/tools/grouping_report.py`: `--content` loads vectors read-only (current `MODEL_ID`,
  matching signatures), compares v4 vs. v5, and sweeps the content thresholds with `--sweep`.
- Docs: `specs/003-photo-groups/contracts/grouping-rules.md` points to the version 5 contract;
  `CLAUDE.md`; Quick Start text if it explains grouping; `README.md` feature list.

## Project Structure

### Documentation (this feature)

```text
specs/011-content-grouping/
├── spec.md
├── plan.md              # this file
├── research.md          # C1–C6
├── data-model.md
├── quickstart.md
├── contracts/
│   └── grouping-rules.md   # version 5, rule 4c
├── checklists/
│   └── requirements.md
└── tasks.md             # /speckit-tasks
```

### Source Code (repository root)

```text
src/laica/
├── core/grouping.py            # rule 4c, Thresholds, suggest(content=)
├── ui/window/groups.py         # content_vectors(), pass to suggest
└── ui/descriptions.py          # request_regroup when a day is fully described

tests/
├── helpers/                    # synthetic content vectors for fixtures
├── unit/test_grouping.py       # rule 4c, version 4 equality
├── unit/test_grouping_report.py
├── ui/test_groups.py           # regroup on described day, user groups kept, selection kept
├── perf/test_budgets.py        # SC-003
└── tools/grouping_report.py    # --content, sweep
```

**Structure Decision**: Existing single-project layout; the rule lives in pure `core/` (no Qt),
the window only collects inputs, as for rule 4b.

## Complexity Tracking

None.
