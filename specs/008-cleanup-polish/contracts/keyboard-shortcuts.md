# Contract: Keyboard Shortcuts (feature 008 changes)

This extends features 001–007. "Mod" means Ctrl / Cmd. `tests/ui/test_shortcut_contract.py`
mirrors this table.

| Action id | Action | Default key(s) | Context | Effect |
|-----------|--------|----------------|---------|--------|
| `status.view` | View details | Mod+Shift+V | G, L | **New.** Opens the status bar's view box: view mode switches, thumbnail size, badges / hints |
| `status.filters` | Filter details | Mod+Shift+K | G, L | **New.** Opens the status bar's filter box: chips, person / object filter, Clear all |
| `finalize.confirm` | Confirm: move ticked files to Trash / **Finish culling** | Mod+Enter | F | With nothing rejected, it finishes without touching files, then the window offers the export (Enter = Yes, Esc = No) |

Every existing filter and view key keeps its meaning:
- `Mod+0`…`Mod+4`, `Shift+0`…`Shift+5`;
- `Alt+B`, `Mod+9`, `Escape`;
- `Minus` / `Plus`, `G`, `Shift+G`, `H`, `I`.

The sidebar key `I` now shows a photo-only sidebar.
