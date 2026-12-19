# Keyboard shortcuts: feature 017

Mirrored by `tests/ui/test_shortcut_contract.py`. Contexts: G gallery, L large view, C comparison,
F Finish, **K crop tool (new)**.

| Action id | Keys | Contexts | Meaning |
|-----------|------|----------|---------|
| `edit.rotate_right` | Mod+Alt+Right | G, L | turn the selected / shown photos 90° clockwise |
| `edit.rotate_left` | Mod+Alt+Left | G, L | turn them 90° counter-clockwise |
| `edit.crop` | R | G, L | open the crop tool on the shown photo (from G: opens the large view) |
| `crop.apply` | Enter | K | apply the frame |
| `crop.cancel` | Escape | K | leave without changes |
| `crop.reset` | Backspace, Delete | K | remove the crop (frame = whole picture), stays in the tool |
| `crop.aspect` | A | K | next aspect ratio: original → free → 1:1 → 4:3 → 3:2 → 16:9 → 5:4 |
| `crop.orientation` | O | K | portrait ↔ landscape of the ratio |
| `crop.move` | Arrows (Shift: ×10) | K | move the frame by 1 % (10 %) |
| `crop.resize` | Alt+Arrows (Shift: ×10) | K | move the right / bottom edge by 1 % (10 %) |
| `crop.rotate_right` | Mod+Alt+Right | K | turn the photo (and frame) clockwise |
| `crop.rotate_left` | Mod+Alt+Left | K | counter-clockwise |
| `compare.grid_larger` | Alt+Plus | C | more photos per page (next size up) |
| `compare.grid_smaller` | Alt+Minus | C | fewer photos per page |
| `finish.flat_toggle` | Alt+F | F | "All into one folder" on / off |

Undo / redo (Mod+Z, Mod+Shift+Z) cover rotate and crop in G and L. R in G / L is free (restore
uses Mod+R; Finish's R is context F).
