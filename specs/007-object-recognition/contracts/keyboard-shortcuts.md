# Contract: Keyboard Shortcuts (feature 007 changes)

This extends features 001–006. "Mod" means Ctrl / Cmd. Contexts: G gallery, L large view.
`tests/ui/test_shortcut_contract.py` mirrors this table, and the user can change every key.

There are no new default keys. Subjects and objects reuse the frames, find and filter keys
(FR-010, FR-012), so the key map stays small. Only the labels of three existing actions change.

| Action id | Action | Default key(s) | Context | Effect |
|-----------|--------|----------------|---------|--------|
| `people.frames` | Frames on / off (faces, subjects, objects) | Shift+F | L | Face frames as before; also the main subject's outline and the named objects' frames with labels; "Nothing recognised" when empty. *Label changed* (was "Face frames on / off") |
| `people.find` | Find person or object… | Mod+F | G, L | The same search field; objects in the folder are listed after the matching persons with their photo counts ("dog — 12 photos"); Enter filters, Shift+Enter adds "together", Alt+Enter adds "either". *Label changed* |
| `people.filter_toggle` | Person / object filter on / off | Mod+9 | G, L | Re-applies or removes the last filter (persons and objects). *Label changed* |
| `view.subjects_enabled` | Subject and object recognition on / off | — (can be bound) | G, L | **New.** Same as the switch in Settings; off means no analysis, and focus suggestions and grouping work as before feature 007. Also in the View menu |

Every action is in the shortcut sheet, the searchable list and the menus. The key hints show
"Shift+F frames" in the large view, as before.
