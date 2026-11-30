# Contract: Keyboard Shortcuts

This is the user-facing keyboard interface for this feature (FR-029, constitution Principle VII).
"Mod" means Ctrl on Windows and Linux, and Cmd on macOS. Context: G = gallery, L = large view,
F = finalize overview, R = restore banner focused.

## Navigation and decisions

| Action | Default key(s) | Context | Effect |
|--------|----------------|---------|--------|
| Open folder | Mod+O | G, L | Native folder dialog |
| Settings | Mod+, | G, L | Opens the settings screen (FR-010e) |
| Next / previous item | → / ← | G, L | Moves the selection (G) or the displayed item (L). In L, zoom and position are kept |
| Row down / up | ↓ / ↑ | G | Moves by one row |
| First / last item | Home / End | G, L | |
| Page down / up | PgDn / PgUp | G | Moves by one visible page |
| Extend selection | Shift+arrow, Shift+click, Mod+click | G | Selects several items |
| Select all | Mod+A | G | Selects all items that pass the current filter |
| Keep | P | G, L | Marks the selected item(s) `KEEP`; auto-advances |
| Reject | X | G, L | Marks the selected item(s) `REJECT`; auto-advances; no file change |
| Clear mark | U | G, L | Sets the mark to `NONE` |
| Rate 1–5 | 1–5 (main row or numpad) | G, L | Sets the rating; does not change the mark; does not auto-advance |
| Clear rating | 0 | G, L | Sets the rating to 0 |
| Undo / Redo | Mod+Z / Mod+Shift+Z (Mod+Y also redoes on Windows and Linux) | G, L, F | Also undoes a restore |
| Toggle auto-advance | A | G, L | Shows a brief status message |
| Thumbnails smaller / larger | − / + (also =) | G | Step size 32 px; range 96–512 px |
| Filter: all / kept / rejected / unmarked | Mod+0 / Mod+1 / Mod+2 / Mod+3 | G, L | Mark filter |
| Filter: minimum rating | Shift+1 … Shift+5, Shift+0 clears | G, L | Combined with the mark filter |
| Clear all filters | Esc (when a filter is active) | G | |
| Shortcut overview | ? (also F1) | everywhere | Toggles the shortcut overlay |

## Large view

| Action | Default key(s) | Context | Effect |
|--------|----------------|---------|--------|
| Large view on/off | Enter or Space | G, L | Opens the large view (G) or closes it (L) |
| Leave large view | Esc | L | Returns to the gallery with the last viewed item selected |
| Zoom toggle fit ↔ 100% | Z | L | Centres on the mouse pointer if it is over the image, otherwise on the image centre |
| Zoom in / out one step | + (also =) / − | L | Steps through fit → 50% → 75% → 100%, skipping levels that are not larger than fit |
| Pan | Shift+arrow keys (10% of view per press), mouse drag | L, zoomed | |

## Finalize overview

| Action | Default key(s) | Context | Effect |
|--------|----------------|---------|--------|
| Finalize | Mod+Enter | G, L | Opens the overview |
| Move between rows | ↑ / ↓ | F | Rows are items, with their files indented below |
| Tick / untick | Space | F | On a file row: toggles that file. On an item row: toggles all of its image files |
| Take item out of removal set | U, Delete or Backspace (the Mac delete key) | F | Item mark → `NONE`; totals update. Never removes files |
| Confirm finalize | Mod+Enter | F | Second confirmation needed if the trash is unavailable |
| Cancel finalize | Esc | F | No change on disk; unticked files are discarded |

## Restore banner (moved folder)

| Action | Default key(s) | Context | Effect |
|--------|----------------|---------|--------|
| Restore earlier marks | Mod+R | G, L while the banner is shown | One undoable change (FR-017c) |
| Start fresh | Mod+Shift+R | G, L while the banner is shown | Not asked again for this folder |
| Dismiss banner | Esc | R | No decision; asked again next time |

**Rules**:

- In the finalize overview, the Delete key never removes files; it only takes an item out of the
  removal set. The only action that removes files is confirming finalize.
- Keys whose meaning depends on the view (−, +, Shift+arrow, Esc) are routed by the active view
  through a single action registry (research R13). Each key has exactly one meaning per context.
- Number and Shift+number shortcuts are matched by the physical key, not by the typed character,
  so Shift+1 works on keyboards where it produces `!` or other symbols (US, DE, FR layouts).
- Shortcuts are application-wide, except while a text field has focus; this feature has no text
  fields.
- Every shortcut in this contract is shown in the shortcut overview and in the matching tooltips
  or menu entries.
- Default keys are fixed in this feature. Customisation comes later (spec assumption).
