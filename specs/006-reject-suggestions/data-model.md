# Data Model: Suggested Rejects (feature 006)

Culling catalog schema **v3 → v4** (additive migration). Face-derived values stay in
`people.sqlite3` (feature 005).

## QualityMeasure (table `item_quality`)

| Field | Type | Rules |
|-------|------|-------|
| `folder_id` | int | FK folder_session |
| `item_key` | str | base key of the culling unit's preview source |
| `signature` | str | preview file name:size:mtime; a different signature → measured again |
| `version` | int | `QUALITY_VERSION`; older rows are measured again |
| `data` | blob | packed measurements (research R2): exposure stats (6 × float32), sharpness map 12 × 8 float16, `sharp_peak`, `sharp_median`, `detail` |

Unique (`folder_id`, `item_key`). Never written into the photo folder.

## SuggestionState (table `suggestion_state`)

| Field | Type | Rules |
|-------|------|-------|
| `folder_id`, `item_key` | | unique pair |
| `state` | enum | `CONFIRMED` (rejected from the section — stays in the section, FR-011) or `DISMISSED` (taken back — not suggested again for `reasons`, FR-013) |
| `reasons` | str | comma-separated reason ids the state applies to |
| `signature` | str | photo signature when decided; a changed file voids `DISMISSED` (edge case) |

Transitions (per item): *none* → open suggestion (derived) → `CONFIRMED` (reject) or `DISMISSED`
(not a reject / keep / unmark); `CONFIRMED` → `DISMISSED` (taken back from the section: keep /
unmark); undo restores the previous state exactly. A new reason that was not dismissed makes a
`DISMISSED` photo an open suggestion again (only that reason is shown).

## Suggestion (derived, not stored)

`Suggestion(item_key, reasons: tuple[ReasonHit, ...])` with `ReasonHit(reason, strength 0–1,
detail: str)` — computed by `core/rejects.py` from QualityMeasure + context (stack role, faces,
eye states, level, switches, user decision, SuggestionState). Section membership:
open suggestions and `CONFIRMED` items; never items the user marked keep/reject themselves without
a suggestion (FR-002, FR-011a).

## Reason (enum)

`BLACK`, `BLURRED`, `SUBJECT_SOFT`, `WHITE`, `EXPOSURE`, `ACCIDENTAL`, `EYES_CLOSED`,
`DUPLICATE` — this order is the section's sub-heading order (clarification). Labels and limits:
[contracts/suggestion-rules.md](contracts/suggestion-rules.md). `DUPLICATE` never puts a photo in
the section (it is a tab in the group, FR-015b).

## Group duplicate switch (column `photo_group.dup_check`, int 0/1)

Default 0. Group edits (feature 003) carry it by members: a group after an edit has it when any
group it took members from had it — rename keeps it, merge → on if either was on, split → both
parts, a new group made from photos of a switched-on group → on. Settings switch "for all groups" is the preference
`rejects.duplicates` (default off).

## SuggestionChange (undo history)

`item_keys`, `marks_before: {key: Mark}`, `mark_after: Mark | None` (None = marks unchanged),
`states_before: {key: SuggestionState | None}`, `states_after: {key: SuggestionState | None}`,
`label` ("Reject all suggested", "Not a reject", …). Applied and undone as one step.

## Face eye state (people.sqlite3, table `face`, new column `eyes_closed`)

float 0–1 or NULL (not measured / face too small). Written by the face analysis (research R6);
removed with the face data. People schema bump; existing faces are measured again only when their
photo is analysed again (no forced re-analysis).

## Preferences

| Key | Default | Meaning |
|-----|---------|---------|
| `rejects.level` | `cautious` | `cautious`, `normal`, `off` (off: no section, no analysis) |
| `rejects.off` | `""` | comma-separated reasons switched off |
| `rejects.duplicates` | `false` | weaker near-duplicates for all groups |
| `rejects.section_open` | `true` | the section is expanded (view state) |
| `view.sharpness_mask` | `false` | sharpness mask shown in the large view / comparison view |
| `view.sharpness_mask_colour` | `accent` | `accent` or `contrast` (for bright photos) |

## SharpnessMask (in memory only)

8-bit alpha mask of the shown preview (research R12), keyed by item signature and preview size;
cache of the current photo ± 2; never written to disk.
