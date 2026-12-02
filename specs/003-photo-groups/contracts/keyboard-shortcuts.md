# Contract: Keyboard Shortcuts (feature 003 additions)

This contract extends feature 001's
[keyboard-shortcuts.md](../../001-core-culling-gallery/contracts/keyboard-shortcuts.md) and
feature 002's [keyboard-shortcuts.md](../../002-help-zoom-qol/contracts/keyboard-shortcuts.md).
All rows and rules there still apply. "Mod" = Ctrl on Windows and Linux, Cmd on macOS; "Alt" =
Option on macOS. Contexts: G = gallery, L = large view, C = comparison (new), F = finalize
overview, E = export overview (new), R = restore banner, all = everywhere.

`tests/ui/test_shortcut_contract.py` mirrors the tables below.

## New actions — groups (US1, US2, US5)

| Action id | Action | Default key(s) | Context | Effect |
|-----------|--------|----------------|---------|--------|
| `group.next` | Next group | Alt+Down | G, L | Selects the first photo of the next group (in the large view: shows it) |
| `group.prev` | Previous group | Alt+Up | G, L | First photo of the previous group, or of the current group if not on its first photo |
| `group.merge_next` | Merge with next group | M | G | Current group + the next group in gallery order; undoable |
| `group.merge_prev` | Merge with previous group | Shift+M | G | Current group + the previous group; undoable |
| `group.merge_selected` | Merge the groups of the selected photos | J | G | All groups that contain a selected photo become one group (earliest keeps its id and name); undoable |
| `group.new_from_selection` | New group from the selected photos | Shift+J | G | Exactly the selected photos form a new group; undoable |
| `group.split` | Split group before this photo | S | G | Current photo and the following members form a new group; nothing happens on a group's first photo (message) |
| `group.move_next` | Move selected photos to next group | Alt+Right | G | Into the group after the current one; undoable |
| `group.move_prev` | Move selected photos to previous group | Alt+Left | G | Into the group before the current one; undoable |
| `group.rename` | Rename group… | F2 | G, L | Opens a name field over the group's name in the gallery (from the large view: back to the gallery first); Enter or leaving the field saves, Esc cancels |
| `group.regroup` | Regroup folder automatically… | Mod+Shift+G | G | Confirmation, then discards all manual group changes and names; undoable |
| `view.groups` | Group bands on / off | Shift+G | G, L | Bands and name pills in the gallery ↔ plain gallery; remembered |
| `view.group_gallery` | Group gallery on / off | G | G, L | Gallery (fix groups) ↔ group gallery (a row per group: pick the best); remembered (US7) |
| `group.reject_rest` | Reject the group's unmarked photos | Shift+X | G, L | One undoable step; in the group gallery with auto-advance, moves to the next group (US7) |
| `group.reject_all` | Reject the whole group | Mod+Shift+X | G, L | All photos of the group, kept ones too; one undoable step (US7) |
| `view.key_hints` | Key hints on / off | H | G, L, C | The bottom-left panel with the keys for the current mode; remembered (US7) |

## New actions — comparison (US3)

| Action id | Action | Default key(s) | Context | Effect |
|-----------|--------|----------------|---------|--------|
| `compare.open` | Compare group… | C | G, L | Opens the comparison for the current group (candidates: research G9) |
| `compare.focus_left` / `_right` / `_up` / `_down` | Move focus between photos | Left, Right, Up, Down | C | Moves focus within the 2×2 grid; past the last/first row the grid slides by one row |
| `compare.page_next` / `compare.page_prev` | Next / previous four | PageDown, PageUp | C | Slides by one page |
| `compare.first` / `compare.last` | First / last candidates | Home, End | C | |
| `compare.remove` | Remove photo (reject) | X, Delete, Backspace | C | Marks the focused photo rejected and refills the grid; undoable |
| `compare.keep` | Keep | P | C | Marks the focused photo kept (stays in the grid) |
| `compare.clear` | Clear mark | U | C | |
| `compare.rate_1`–`compare.rate_5`, `compare.rate_0` | Rate 1–5, clear rating | 1–5, 0 | C | Rates the focused photo |
| `compare.threshold_1`–`_5`, `compare.threshold_0` | Candidates: ≥ n stars / all | Shift+1–5, Shift+0 | C | Rebuilds the candidate list from the group with that threshold (Shift+0: all members) |
| `compare.zoom_toggle` | Zoom fit ↔ 100 % (all photos) | Z | C | Synchronised, centred on the focused photo's pointer position |
| `compare.zoom_in` / `compare.zoom_out` | Zoom step | Plus, Minus | C | As the large view's steps, for all photos |
| `compare.finish` | Done: keep the remaining photos | Enter | C | Marks all remaining candidates kept (one undoable step; non-candidates untouched), then back to the gallery on the focused photo |
| `compare.close` | Leave comparison | Escape | C | Back to the gallery on the focused photo, no further mark |

`edit.undo` / `edit.redo` gain context C. `help.*`, `view.fullscreen`, `view.sidebar`
(I) and `view.chrome` (Tab) also work in C.

## New actions — export and filters (US4, US6)

| Action id | Action | Default key(s) | Context | Effect |
|-----------|--------|----------------|---------|--------|
| `file.export` | Export kept photos by group… | Mod+E | G, L | Opens the export overview (nothing moves until confirmed) |
| `file.reset_folder` | Clear culling progress for this folder… | Mod+Shift+Backspace | G, L | After a confirmation: marks, ratings, groups, analysis, export log and cached thumbnails of the folder are removed; the folder reopens fresh (photo files untouched) |
| `settings.reset` | Reset all settings and shortcuts to defaults… | — (Edit menu, Settings) | G, L | After a confirmation; culling progress and recent folders are kept |
| `filter.unrated` | Show unrated | Mod+4 | G, L | Only photos without stars; clears a minimum-star filter |

The export overview is a dialog with its own shortcut context **E** ("Export overview"):
`export.move` Enter / Mod+Enter = Move (only when the confirmation checkbox is ticked),
`export.cancel` Esc = Cancel (while moving: stop after the current photo), `export.rename` F2 =
rename the selected folder row (and its group), `export.show_unmarked` Mod+U = "Show unmarked
photos" (closes the overview and applies the unmarked filter).

## Custom shortcuts

Every action LAICA handles itself can get other keys in Help ▸ Keyboard Shortcuts (select,
Change… or double-click, press the keys; a key in use where the action applies is offered to be
taken over; Reset / Reset all). Custom keys are stored in the preference `keys.custom` and
restored at start; the tables above are the defaults. Keys handled by the gallery list itself
(arrows, Home/End, PageUp/Down, Mod+A) cannot be changed.

## Menus

- **File**: … · Export Kept Photos by Group… (Mod+E).
- **View**: … · Show Groups (G).
- **Group** (new menu): Next Group · Previous Group · separator · Merge with Next · Merge with
  Previous · Split Before This Photo · Move to Next Group · Move to Previous Group · separator ·
  Rename Group… · Compare Group… · separator · Regroup Folder Automatically….
- **Cull ▸ Filter**: … · Show Unrated (Mod+4).

## Rules (additions)

- `G`, `M`, `S`, `C`, `H` are new single-key bindings; none was bound before in G or L.
- The group gallery is a mode of the gallery page (context G): every gallery key works there.
  Group headers have buttons for Compare, Reject unmarked and Reject group. `F2` is a new key
  name in the registry.
- Context C is active while the comparison page is shown; L-only actions do not apply there.
- Single keys never act while the group name field (a text field) has focus.
