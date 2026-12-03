# Contract: Keyboard Shortcuts (feature 006 additions)

Extends features 001–005. "Mod" = Ctrl / Cmd. Contexts: G gallery, L large view, F finalize.
`tests/ui/test_shortcut_contract.py` mirrors this table. All keys can be changed by the user. Keys
were chosen from the ones free in G / L; the registry's clash check confirms them at
implementation.

| Action id | Action | Default key(s) | Context | Effect |
|-----------|--------|----------------|---------|--------|
| `rejects.jump` | Go to "Suggested to remove" | Shift+R | G, L | Selects the first photo of the section (opens the section if collapsed) |
| `rejects.next` | Next suggestion | B | G, L | Next open suggestion (wraps); in L the large view follows |
| `rejects.prev` | Previous suggestion | Shift+B | G, L | |
| `rejects.reject_all` | Reject all suggested | Mod+Shift+B | G, L | All open suggestions (active filters respected) → rejected, stay in the section; one undo step; message with the number |
| `rejects.dismiss` | Not a reject | D | G, L | Selected suggested photo(s) / marked duplicates leave the section / lose the tab, unmarked, not suggested again; one undo step |
| `rejects.details` | Show why | Shift+D | L | Marks the checked faces and the sharpest area and shows the detail text |
| `rejects.group_duplicates` | Suggest weaker duplicates in this group on / off | Mod+Shift+D | G, L | For the current photo's group; also in the group's right-click menu |
| `rejects.group_reject_marked` | Reject marked duplicates of this group | Alt+Shift+X | G, L | One undo step; frames stay in the group, shown as rejected |
| `view.sharpness_mask` | Sharpness mask on / off | Shift+S | L, C | Coloured overlay on the sharp areas (any photo); remembered between sessions; also in the View menu |
| `filter.suggested` | Filter: suggested to remove | Alt+B | G, L | Sidebar filter chip; shows only the section |
| `finalize.review_suggestions` | Review open suggestions | R | F | Closes the overview and jumps to the section (only when suggestions are open) |

Existing keys keep their meaning on suggested photos: **X** (reject) confirms a suggestion (stays
in the section, shown as rejected); **P** (keep) and **U** (unmarked) take it back into its group;
**Mod+Z** undoes any of these in one step.

Every action is in the shortcut sheet, the searchable list, the menus (a "Suggestions" part of the
Cull menu) and the key hints (when a suggested photo is selected: X reject, D not a reject, P keep,
B next).
