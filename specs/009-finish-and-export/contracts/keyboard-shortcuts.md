# Contract: Keyboard Shortcuts (feature 009 changes)

This extends features 001–008. "Mod" means Ctrl / Cmd. `tests/ui/test_shortcut_contract.py`
mirrors this table.

| Action id | Action | Default key(s) | Context | Effect |
|-----------|--------|----------------|---------|--------|
| `cull.finalize` | Finish: export kept, trash rejected… | Mod+Enter | G, L | **Changed.** Opens the Finish overview (whole folder), Trash part focused |
| `file.export` | Finish: export kept photos… | Mod+E | G, L | **Changed.** Opens the Finish overview (whole folder), export part focused |
| `cull.finish_group` | Finish this group… | Mod+Shift+Enter | G, L, C | **New.** Finish overview for the current group; only when all its photos are decided |
| `finalize.confirm` | Finish (when confirmed) | Mod+Enter | F | **Changed.** Runs export and Trash parts |
| `finish.export_toggle` | Export part on / off | Alt+E | F | **New** |
| `finish.trash_toggle` | Trash part on / off | Alt+T | F | **New** |
| `finish.prefix_toggle` | Date and number names on / off | Alt+N | F | **New** |
| `finish.choose_target` | Choose export folder… | Mod+O | F | **New** (was the Choose… button only) |
| `finish.rename` | Rename the selected folder (and group) | F2 | F | **Moved** from E (`export.rename`) |
| `finish.show_unmarked` | Show unmarked photos instead | Mod+U | F | **Moved** from E (`export.show_unmarked`) |
| `compare.link_zoom` | Link zoom on / off | L | C | **New** |
| `compare.zoom_toggle`, `compare.zoom_in`, `compare.zoom_out` | Zoom (focused photo / all photos) | Z, Plus, Minus | C | **Changed**: the focused photo unless Link zoom is on |

## Removed

- Context E and its actions `export.move`, `export.cancel`, `export.rename` and
  `export.show_unmarked`. They are replaced by the F actions above.
- `Esc` in F cancels (`finalize.cancel`, unchanged).

## Unchanged in F

`Down` / `Up` (rows), `Space` (tick), `U` / `Delete` / `Backspace` (take out), `R` (review
suggestions) and `Esc` (cancel) keep their meanings.

## Custom bindings

Users' custom bindings for removed `export.*` ids are dropped with a one-time note. Custom
bindings for kept ids stay.
