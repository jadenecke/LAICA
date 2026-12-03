# Contract: Keyboard Shortcuts (feature 005 additions)

Extends features 001–004. "Mod" = Ctrl / Cmd. Contexts: G gallery, L large view, C comparison,
**P people section** (the sidebar's People list has focus), **B person library** dialog (new),
**S "Sort people" board** (new).
`tests/ui/test_shortcut_contract.py` mirrors this table. All keys can be changed by the user.

| Action id | Action | Default key(s) | Context | Effect |
|-----------|--------|----------------|---------|--------|
| `people.find` | Find person… | Mod+F | G, L | A small search field: type part of a name (or "unnamed"), Enter filters by that person; Shift+Enter adds the person "together", Alt+Enter adds "either" |
| `people.filter_toggle` | Person filter on / off | Mod+9 | G, L | Re-applies or removes the last person filter |
| `people.focus` | Go to the People section | Shift+P | G, L | Moves focus to the sidebar's People list (opens the sidebar if hidden) |
| `people.filter_this` | Show this person's photos | Enter | P | Filter by the selected person / cluster (Shift+Enter: add "together", Alt+Enter: add "either") |
| `people.name` | Name person… | F2 | P | Name the selected cluster (new or existing person) or rename the person |
| `people.merge_next` | Merge with next | M | P | Merge the selected person / cluster with the next in the list |
| `library.data` | Show stored data of this person | I | B | Everything stored about the person (record, example faces as numbers, linked faces, "not this person" answers); thumbnails listed by size only. Copy all |
| `people.merge_selected` | Merge the selected people into one | Shift+M | P | Several rows selected (Mod / Shift + click), also from the right-click menu; dragging rows onto another row does the same. One undoable step; a name the user gave wins over "Unnamed person N" |
| `people.ignore` | Ignore faces | Delete, Backspace | P | Mark the selected cluster's faces as ignored |
| `people.leave` | Back to the photos | Escape | P | Focus returns to the gallery / large view |
| `people.confirm` | Confirm suggestions in this photo | Y | G, L | Suggested names in the current photo become confirmed |
| `people.confirm_person` | Confirm all suggestions of this person | Shift+Y | G, L, P | One undoable step |
| `people.reject` | Not this person | — (no default key) | G, L, P | From the People section, the face-frame menu or the right-click menu; the user can assign a key |
| `people.frames` | Face frames on / off | Shift+F | L | Frames with names / "?" on the photo; click a frame to name, correct or ignore |
| `people.library` | Person library… | Mod+Shift+P | G, L | Opens the library dialog (context B) |
| `library.delete` | Delete person… | Delete | B | Confirmation (not undoable) |
| `library.rename` | Rename | F2 | B | |
| `library.merge` | Merge selected persons | M | B | All folders; confirmed, **not undoable** (the history covers only the open folder; M in the People list stays undoable) |
| `library.open_folder` | Open folder filtered to this person | Enter | B | On a folder row of the selected person |
| `library.clear_all` | Clear all people data… | Mod+Shift+Delete | B | Confirmation (not undoable) |
| `people.board` | Sort people… | Mod+Shift+M | G, L, P | Opens the "Sort people" board (context S): every person, face group and single face of the folder as large tiles, look-alikes side by side |
| `board.merge` | Merge the selected tiles into one person | M | S | Like Shift+M in the People list (one undoable step; a name the user gave wins); dragging tiles onto a tile does the same |
| `board.name` | Name person… | F2 | S | Also double-click |
| `board.similar` | Look-alikes of this one first | S | S | The selected tile first, then all others from most to least alike, with how alike (0–1) |
| `board.reorder` | Look-alikes side by side | O | S | Back to the look-alike order |
| `board.singles` | Single faces on / off | Shift+S | S | Faces in no group yet (shown by default) |
| `board.ignore` | Forget / ignore these faces | Delete, Backspace | S | As in the People list |
| `edit.undo` / `edit.redo` | Undo / redo | Mod+Z / Mod+Shift+Z | S | The board's edits are in the folder's undo history |
| `people.window_scope` | Switch: this folder / all folders | V | S, B | The People window (change request): "This folder" (context S, the former "Sort people" board) and "All folders" (context B, the former person library) are one window in the board's style |
| `people.all_faces` | All faces of this person… | Space (or double-click a tile) | S, B | A window with all faces of the tile, large, most alike first |
| `people.move_faces` | Move the selected faces to another person… | A | S, B | From the faces under the tiles (drag the divider for more rows) or the faces window, sorted most alike first so faces merged in by mistake gather at the end; to an existing or new person. Faces of the open folder: undoable; faces of other folders: confirmed, not undoable. Examples follow the faces |
| `people.clear_folder` | Clear face data of this folder… | — (People menu) | G | Confirmation |
| `view.faces_enabled` | Face recognition on / off | — (settings, People menu) | G, L | Shows the explanation when switched on and consent is not given |

Every new action is in the shortcut sheet, the searchable list, the People menu, the right-click
menu (person entries on a photo) and the key hints (P context: Enter filter, F2 name, M merge,
Delete ignore, Esc back). Right-clicking a row of the People list selects it and opens a menu of
the P actions for it (show photos, add together / either, name or rename, merge with the next,
confirm all suggestions, forget / ignore these faces, person library); no new keys.

Escape in G keeps its meaning (clear filters, then close an open stack); the person filter is
cleared with the other filters.
