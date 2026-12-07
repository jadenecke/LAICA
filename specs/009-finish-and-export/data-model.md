# Data Model: Finish and Export

No catalog schema change. All entities are in memory; preferences are key/value settings.

## FinishScope

| Field | Type | Rule |
|-------|------|------|
| `group_id` | `str \| None` | `None` = the whole folder; otherwise one group |
| `keys` | `frozenset[str]` | Item keys in scope. Group: members + other frames of closed stacks; whole folder: all present items |

Validation: for a group scope, every key's mark is KEEP or REJECT (else not plannable).

## FinishPlan

| Field | Type | Rule |
|-------|------|------|
| `id` | `str` | New per plan; the confirmation binds to it |
| `scope` | `FinishScope` | |
| `export` | `ExportPlan \| None` | `None` when the export part is off or nothing is kept in scope |
| `removal` | `RemovalPlan \| None` | `None` when the Trash part is off or nothing is rejected in scope |
| `unmarked_keys` | `tuple[str, ...]` | Unmarked items in scope (always empty for a group scope); never touched |
| `prefix` | `bool` | Date + number names on |

Rules:
- `is_empty` = both parts `None` → the overview shows "Nothing to do" and cannot confirm.
- A plan is rebuilt (new `id`) whenever a switch, tick, rename or the target changes.

## FinishConfirmation

Same pattern as `RemovalConfirmation` / `ExportConfirmation`: created only through
`FinishConfirmation.from_user(plan)`; `execute` raises `ConfirmationMismatchError` if
`plan_id` differs.

## FinishResult

| Field | Type | Rule |
|-------|------|------|
| `export` | `ExportResult \| None` | |
| `removal` | `RemovalResult \| None` | `None` also when the export was cancelled (Trash part not started) |
| `cancelled` | `bool` | |

## ExportEntry (changed)

`target_names` now carries the prefixed names when `ExportPlan.prefix` is on.

New fields on `ExportPlan`:

| Field | Type | Rule |
|-------|------|------|
| `prefix` | `bool` | |
| `first_number` | `int` | 1 + highest number found in the target (contracts/export-names.md) |

New `ExportEntry` field:

| Field | Type | Rule |
|-------|------|------|
| `number` | `int \| None` | The photo's number; `None` without prefix |

## ComparisonSession (changed)

| Field | Type | Rule |
|-------|------|------|
| `views` | `dict[str, ViewerState]` | Per candidate key; a missing key = fit. Replaces `view` |
| `linked` | `bool` | From the preference `compare.link_zoom`. When on, every tile uses the focused key's state (clamped per tile) |

Transitions:
- Link switched on: every key gets the focused key's state.
- Link switched off: each key keeps the state it shows.
- A candidate that slides into a slot without its own entry is shown at fit, or at the linked
  state.

## Preferences (new)

| Key | Default | Meaning |
|-----|---------|---------|
| `finish.prefix` | `true` | Date + number names |
| `finish.export_on` | `true` | Export part switched on when the overview opens |
| `finish.trash_on` | `true` | Trash part switched on when the overview opens |
| `compare.link_zoom` | `false` | Comparison zoom linked |

The existing preference `export.last_target_parent` (the default target's parent) is reused unchanged.
