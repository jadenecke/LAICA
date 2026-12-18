# Contract: Keyboard Shortcuts (feature 013 changes)

This extends features 001–012. "Mod" means Ctrl / Cmd. `tests/ui/test_shortcut_contract.py`
mirrors this table.

| Action id | Action | Default key(s) | Context | Effect |
|-----------|--------|----------------|---------|--------|
| `file.open_anonymous` | Open folder anonymously… | Mod+Alt+O | G, L | **New.** Choose a folder, then where its dataset file goes; opens it as an anonymous session |
| `file.open_dataset` | Open anonymous dataset… | Mod+Alt+Shift+O | G, L | **New.** Choose a dataset file and continue it |
| `file.delete_dataset` | Delete this anonymous dataset… | Mod+Alt+Shift+Delete | G, L | **New.** Only in an anonymous session; after confirmation closes it and overwrites and removes the file |
| `app.delete_all_data` | Delete all LAICA data… | Mod+Alt+Shift+R | G, L | **New** (US5). Lists LAICA's files, deletes them after the typed word "confirm"; LAICA closes |
| `status.anonymous` | Anonymous session details | Mod+Shift+Y | G, L | **New.** Opens the status bar's "Anonymous" box (dataset location, what is and is not stored) |

All are in the File menu (the last only while a dataset is open) and the shortcut reference.
