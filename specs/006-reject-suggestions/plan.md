# Implementation Plan: Suggested Rejects

**Branch**: `006-reject-suggestions` | **Date**: 2026-12-03 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/006-reject-suggestions/spec.md`

## Summary

After the similarity descriptors, LAICA measures every photo once in the background (decode pool,
1600 px preview): exposure statistics and a 12 × 8 sharpness map, cached in the culling catalog.
Pure rules turn these measurements — together with stacks, faces and the chosen level — into explainable suggestions (black, blurred, subject out of focus, white, badly
exposed, accidental, eyes closed). Suggested photos are shown in a "Suggested to remove" section
after the last group, ordered by reason; the section is only a view, so a photo's group membership
never changes and taking it back (not a reject / keep / unmark) puts it back where it belongs.
"Reject all suggested" is one undoable step; rejected suggestions stay in the section. Weaker
near-duplicates are opt-in per group and shown as tabs inside the group. Nothing is rejected or
removed without the user; finalize treats open suggestions as not rejected.

## Technical Context

**Language/Version**: Python 3.12

**Primary Dependencies**: existing (PySide6, Pillow, NumPy, OpenCV headless from feature 005). No
new library. Possibly one small bundled model for closed eyes (research R6) — only if its licence
is clearly permissive; otherwise that reason is left out.

**Storage**: culling catalog schema v3 → **v4** (`item_quality`, `suggestion_state`,
`photo_group.dup_check`); `people.sqlite3` gets `face.eyes_closed`; preferences `rejects.*`.

**Testing**: pytest, pytest-qt (offscreen); synthetic images generated in tests (black, white,
blurred, sharp texture with a soft "face" area, stacks); opt-in `samples` calibration with
`testdata/rejects/expected.json`; perf budget P12.

**Target Platform**: Windows, macOS (arm64 / x86_64), Linux — unchanged.

**Project Type**: Desktop application (single project, `src/laica`).

**Performance Goals**: no measurable slowdown of folder opening and browsing (P1–P4); measurements
for 1,000 photos ≤ 5 min CPU-only, expected 1–2 min (SC-006); re-deriving suggestions after a level
change ≤ 50 ms for 1,000 photos; section shown at once from the cache on re-open.

**Constraints**: offline; never write into photo folders; analysis only after `metadata_settled`
and the descriptors, in the decode pool; no automatic decisions (Principle II); stack-aware
(Principle VI).

**Scale/Scope**: 11 new actions (incl. the sharpness mask), 1 new change type, 2 new core modules, 1 imaging task, gallery
section rendering in both gallery modes, settings page part, finalize line.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Check | Status |
|-----------|-------|--------|
| I. Strictly Local | Measured on the user's machine from local previews; results in the local catalog; no network | ✅ |
| II. Suggest, Never Decide | Suggestions are a separate, labelled section / tab with reasons; a reject only from an explicit user action (single, selection, "reject all"); every flag states its reason (FR-003, FR-009) | ✅ |
| III. No Silent Deletion | Open suggestions are never removed; finalize lists only rejected photos and states how many suggestions are open (FR-017) | ✅ |
| IV. Fast and Responsive | Decode-pool task at analysis priority after the descriptors, batched, cached by signature; reasons derived from stored measurements on demand | ✅ |
| V. CPU-First | Gradient / histogram measures in NumPy / OpenCV on the CPU; optional tiny eye model via OpenCV DNN | ✅ |
| VI. Stack-Aware | Pairs once; closed stacks judged by their best frame and taken back as one; brackets / panoramas exempt from exposure / accidental rules | ✅ |
| VII. Keyboard-First | All actions keyed ([contracts/keyboard-shortcuts.md](contracts/keyboard-shortcuts.md)); every decision undoable (SuggestionChange) | ✅ |
| VIII. Portability | No platform-specific code | ✅ |
| IX. Minimal Design | One section after the groups, small reason headings and tabs; details only on request | ✅ |
| Licences (open source) | No new dependency; an eye model only if permissive, added to 005's licence overview | ✅ (conditional, research R6) |

**Post-design re-check (after Phase 1)**: unchanged — all gates pass. No Complexity Tracking
entries.

## Project Structure

### Documentation (this feature)

```text
specs/006-reject-suggestions/
├── plan.md
├── research.md          # R1–R11
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── suggestion-rules.md
│   └── keyboard-shortcuts.md
├── checklists/requirements.md
└── tasks.md             # Phase 2 (/speckit-tasks)
```

### Source Code (repository root)

```text
src/laica/
├── core/
│   ├── quality.py           # NEW: measurements from a greyscale array (exposure stats, sharpness map, per-pixel sharpness mask), pack / unpack
│   ├── rejects.py           # NEW: Reason, ReasonHit, Suggestion, rules, levels, section order, duplicate sets (pure)
│   ├── models.py            # + SuggestionState, SuggestionChange
│   ├── history.py           # + apply / undo SuggestionChange
│   ├── session_store.py     # schema v4: item_quality, suggestion_state, photo_group.dup_check
│   ├── grouping.py          # dup_check follows rename / merge / split
│   ├── people_store.py      # + face.eyes_closed
│   └── finalize.py          # (unchanged rules; the dialog shows the open count)
├── imaging/
│   ├── decode_pool.py       # + quality_batch_task, sharpness_mask_task
│   └── face_models.py       # + eye state (only if the model is licensed, R6)
└── ui/
    ├── rejects.py           # NEW: RejectsController (schedule, cache, derive, actions, undo hooks)
    ├── gallery_model.py     # section ordering in GalleryFilterProxy, SuggestionRole, filter
    ├── gallery_delegate.py  # reason headings, "suggested" / "rejected" look, duplicate tab
    ├── gallery_view.py      # section band (normal) and last pseudo-group (group gallery)
    ├── loupe_view.py        # reason line, "Show why" overlay, sharpness mask layer
    ├── compare_view.py      # sharpness mask per cell
    ├── finalize_dialog.py   # open-suggestions line + review key
    ├── settings_dialog.py   # level, reason switches, duplicates for all groups
    ├── sidebar.py           # count + filter chip
    ├── key_hints.py, shortcuts.py, help_content.py
    └── main_window.py       # wiring, Cull menu "Suggestions", group right-click entry

tests/
├── helpers/quality_images.py        # NEW: synthetic test images
├── unit/test_quality.py, test_rejects.py, test_history_suggestions.py, test_session_store.py (+v4)
├── ui/test_rejects.py, test_shortcut_contract.py (+ rows)
├── integration/test_rejects_samples.py   # opt-in, testdata/rejects/
├── tools/reject_report.py                # calibration sweep
└── perf/test_budgets.py                  # + P12
```

**Structure Decision**: Single project as before; measurements pure in `core/quality.py` (arrays
in, numbers out; decoding stays in `imaging/`), rules pure in `core/rejects.py` (mypy strict), one
UI controller like feature 005's `PeopleController`.

## Complexity Tracking

None.
