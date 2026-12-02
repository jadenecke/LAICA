# Contract: Keyboard Shortcuts (feature 004 additions)

Extends features 001–003. "Mod" = Ctrl / Cmd, "Alt" = Option. Contexts: G gallery, L large view,
C comparison. `tests/ui/test_shortcut_contract.py` mirrors this table. All keys can be changed by
the user (custom shortcuts); these are the defaults.

| Action id | Action | Default key(s) | Context | Effect |
|-----------|--------|----------------|---------|--------|
| `stack.toggle` | Open / close stack | E | G | Opens the closed stack under the selection (its frames appear in place) or closes the open one. Enter on a closed stack's tile also opens it |
| `stack.next` / `stack.prev` | Next / previous stack | Alt+Shift+Down / Alt+Shift+Up | G, L | Selects the next / previous stack |
| `stack.cover` | Make this frame the cover | Shift+E | G, L | Inside an open stack; undoable |
| `stack.make` | Stack the selected photos | T | G | One USER stack from the selected photos (or merges the selected stacks); undoable |
| `stack.take_out` | Take out of stack | Shift+O | G | The selected frames leave their stack; undoable |
| `stack.confirm` | Confirm suggested stack | Shift+K | G, L | SUGGESTED → CONFIRMED |
| `stack.dissolve` | Dissolve stack | Shift+U | G, L | The stack is removed (not suggested again); undoable |
| `filter.composites` | Show composites / HDR | Mod+5 | G, L | Type filter |
| `filter.brackets` | Show brackets | Mod+6 | G, L | Type filter |
| `filter.panoramas` | Show panoramas | Mod+7 | G, L | Type filter |
| `filter.plain` | Show plain photos | Mod+8 | G, L | Type filter |
| `view.type_badges` | Type badges on / off | — (View menu) | G, L | Remembered |

Changed behaviour of existing keys:

- **Enter / Space** (`loupe.toggle`): on a closed stack's tile, Enter opens the stack; Space opens
  the large view of the cover.
- **Escape** (`filter.clear`): clears filters; with no filter active it closes an open stack.
- **P / X / U / 1–5 / 0** on a closed stack's tile apply to all its frames (one undoable step).
- **C** (comparison): a closed stack is one candidate; inside an open stack C compares its frames.

Every new action is in the shortcut sheet, the searchable list, the right-click menu (stack
entries) and the key hints (gallery: E open stack; inside a stack: Shift+E cover, Shift+O take
out, E close).
