# Contract: Keyboard Shortcuts (feature 010)

Additions to the registry (`ui/shortcuts.py`); `tests/ui/test_shortcut_contract.py` mirrors these.

| Context | Key | Action id | Label |
|---------|-----|-----------|-------|
| G, L | Mod+F | `people.find` | Find person, object or description… (relabelled) |
| G, L | Alt+S | `describe.similar` | Similar photos |
| G, L | Alt+D | `describe.search_caption` | Search for this photo's description |
| G | Escape | `filter.clear` | unchanged; also clears a text search |

Menu: View ▸ "Similar photos", "Search for this photo's description".
Settings ▸ AI and people: "Describe photos (search by text)", "Name groups by their content".
