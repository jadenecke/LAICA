# Research: Finish and Export

No open questions were left in Technical Context. Below are the design decisions.

## R1 — One finish on top of the two existing executors

- **Decision**: New `core/finish.py`:
  - `plan_finish(session, grouping, scope, target, *, export_on, trash_on, prefix, …)` returns a
    `FinishPlan` that holds an `ExportPlan | None` and a `RemovalPlan | None`.
  - `FinishConfirmation.from_user(plan)` is the one confirmation.
  - `execute(plan, confirmation, …)` creates the two inner confirmations and runs
    `export.execute`, then `finalize.execute`.
  - `finish.py` never touches files itself and is added to nothing in the removal allow-list.
- **Rationale**: The export and finalize executors already carry all safety rules (no overwrite,
  checks against the plan, no split photo, verified cross-volume copy, Trash backend, permanent
  deletion as a second question). Reusing them keeps those guarantees and their tests.
- **Alternatives considered**: One merged executor, rejected: it duplicates the safety code. Two
  dialogs shown one after the other, rejected: the user asked for one step.

## R2 — One dialog, two panels

- **Decision**: The bodies of `ExportDialog` and `FinalizeDialog` become `ExportPanel` and
  `RemovalPanel` (QWidgets). `FinishDialog` (context F) stacks them:
  - an "Export" heading with a switch, then the export panel;
  - a "Move to Trash" heading with a switch, then the removal panel;
  - a "Stay in the shoot folder" line with "Show unmarked photos";
  - one confirmation tick box, the Finish button, progress and summary.

  Opening with `Mod+E` scrolls to and focuses the export part; `Mod+Enter` focuses the Trash
  part.
- **Rationale**: Each panel's ticks, renames and target checks stay as they are; one confirmation
  binds to the combined plan.
- **Alternatives considered**: Tabs, rejected: the user must see both parts before confirming.

## R3 — Order and failure handling

- **Decision**: Export first, then Trash, in one worker job.
  - If the export is cancelled, the Trash part does not start.
  - A failure of single photos in one part does not stop the other part.
  - The summary lists both results.
- **Rationale**: Kept photos are the valuable ones; moving them first means an interruption never
  leaves the user with trashed rejects but un-exported keepers. Cancelling means "stop now".
- **Alternatives considered**: Trash first, rejected for the reason above. Parallel, rejected:
  progress and cancel would be unclear.

## R4 — Scope "one group"

- **Decision**: `FinishScope(group_id | None)`.
  - The group's units are its members plus the other frames of its closed stacks
    (`expand_closed_stacks`).
  - Allowed only when every unit is KEEP or REJECT. Otherwise the window notifies "N photos of
    this group are still undecided" and selects the first one.
  - `plan_export(keys=…)` and `plan_removal(keys=…)` take the scope's keys. Export folders keep the
    group's name, so a later finish of another group into the same target reuses "Singles" and
    stack sub-folders (existing rule "adds to existing folder").
- **Rationale**: Reuses the plan functions with a filter; no second layout logic.

## R5 — Date + number names

- **Decision**:
  - name = `f"{date:%Y-%m-%d}_{n:04d}_{original}"`. The width grows past 4 digits when needed.
    `date` is `Item.capture_time`, which already falls back to the file time
    (`capture_time_is_fallback`).
  - All files of a photo share the prefix. A sidecar `DSCF1234.RAF.xmp` becomes
    `<prefix>_DSCF1234.RAF.xmp`.
  - Numbering is one running sequence per export folder (clarification Q1 = C):
    - start = 1 + the highest `N` found in names matching `^\d{4}-\d{2}-\d{2}_(\d{4,})_` in the
      target and its sub-folders, up to depth 2 (group folder / stack sub-folder);
    - photos are numbered in capture order (then file name) over the whole plan, not per folder.
  - The clash rule ` (n)` stays as a last resort.
  - `prefix=False` keeps today's names.
- **Rationale**: Unique across repeated per-group finishes without a database lookup. The target
  scan is bounded (two levels; `os.scandir`).
- **Alternatives considered**: Storing the last number in the catalog, rejected: wrong if the
  user moves or deletes exported files, and it is not portable between machines.

## R6 — Auto-advance to the next undecided photo

- **Decision**: `navigation.next_undecided(marks, start)` uses `find_unmarked(marks, start, +1)`.
  `find_unmarked` already wraps and checks `start` last; we exclude `start`. `None` → notify
  "All photos are decided".
  - Used in `after_decision` for the gallery and the group gallery.
  - Used for the large view (instead of `loupe_step(+1)`).
  - Used in the "Suggested to remove" section path (`_next_in_section` with section rows only).
  - Marks are read in proxy order; a closed stack's tile counts as decided only when all frames
    are.
  - The group-reject path ("done with this group" → `group_step(+1)`) stays.
  - Rating never advances.
- **Rationale**: Existing tested helper; the shown order respects filters, groups and sort.

## R7 — Per-photo zoom in the comparison

- **Decision**:
  - `ComparisonSession.view: ViewerState` becomes `views: dict[str, ViewerState]` (per key; a
    missing key = fit), plus `linked: bool`.
  - Pointer input acts on the tile under the pointer; keys act on the focused tile.
  - With `linked` on, today's shared behaviour applies. It is stored as the focused photo's
    state, mapped to every tile as today in `_tile_state`.
  - Switching link on copies the focused photo's state to all photos.
  - A photo that slides in starts at fit, or at the linked state.
  - Preference `compare.link_zoom` (default off).
  - Key `L` in context C (free).
- **Rationale**: Minimal change to `_tile_state` / `zoom_at` / `set_scale`; keeps the option the
  user had.

## R8 — Keys

- **Decision**:
  - `cull.finalize` (`Mod+Enter`, G/L) opens Finish with the Trash part focused.
  - `file.export` (`Mod+E`, G/L) opens Finish with the export part focused.
  - New `cull.finish_group` (`Mod+Shift+Enter`, G/L/C).
  - Context E is retired; its keys move to F: `F2` rename folder, `Mod+U` show unmarked, `Mod+O`
    choose export folder.
  - New in F: `Alt+E` export part on/off, `Alt+T` Trash part on/off, `Alt+N` date + number
    names on/off.
  - `Mod+Enter` confirms (finalize.confirm). It needs the tick box, as today's export did with
    "Move N photos…".
  - New `compare.link_zoom` (`L`, C).
- **Rationale**: Keeps the user's muscle memory for both old keys; one meaning per context.
