# Contract: Keyboard Shortcuts (feature 012 changes)

This extends features 001–011. "Mod" means Ctrl / Cmd. `tests/ui/test_shortcut_contract.py`
mirrors this table.

| Action id | Action | Default key(s) | Context | Effect |
|-----------|--------|----------------|---------|--------|
| `folder.next` | Next folder | Mod+Alt+Down | G, L | **New.** Selects (or shows in the large view) the first photo of the next subfolder in gallery order; at the last folder nothing happens and the status bar says "Last folder" |
| `folder.prev` | Previous folder | Mod+Alt+Up | G, L | **New.** The first photo of the current folder if the selection is not on it, else the first photo of the previous folder |

Both are in the "Navigate" group of the shortcut reference and the View menu. In a flat folder
they report "No subfolders". Group (`Alt+Up/Down`) and stack (`Alt+Shift+Up/Down`) navigation
are unchanged and do not cross folder boundaries differently from before (they simply follow the
gallery order).
