# Contract: Keyboard Shortcuts (additions and changes)

This contract extends feature 001's
[keyboard-shortcuts.md](../../001-core-culling-gallery/contracts/keyboard-shortcuts.md). All
rows and rules there still apply unless changed here. "Mod" = Ctrl on Windows and Linux, Cmd on
macOS. Contexts: G = gallery, L = large view, F = finalize overview, R = restore banner, all =
everywhere (global).

## New actions

| Action id | Action | Default key(s) | Context | Effect |
|-----------|--------|----------------|---------|--------|
| `help.reference` | Keyboard shortcuts (full list, search) | Mod+/ | all | Opens or raises the shortcut reference window with the search field focused |
| `help.quick_start` | Quick start | Shift+F1 | all | Opens the quick-start guide |
| `help.about` | About LAICA | — (menu only) | — | Opens About. On macOS it sits in the application menu |
| `nav.next_unmarked` | Next unmarked photo | N | G, L | Next item with no mark in the current order and filter; wraps; message if none |
| `nav.prev_unmarked` | Previous unmarked photo | Shift+N | G, L | As above, backwards |
| `view.sidebar` | Sidebar (photo info, progress) on / off | I | G, L | Toggles the information sidebar; remembered, shown by default. (Replaced `loupe.info`, the large view's overlay panel, after feature 002.) |
| `view.fullscreen` | Full screen on / off | F; also Ctrl+Cmd+F (macOS) or F11 (Windows, Linux) | G, L | Restores the previous window state when leaving |
| `view.chrome` | Hide / show menu and status bar | Tab | G, L | Status bar, and the menu bar on Windows/Linux; remembered |
| `file.open_recent` | Open recent folder… | Mod+Shift+O | G, L | Pops up the recent-folders menu; arrows + Enter choose |
| `file.reveal` | Show in Finder / Explorer / File Manager | Mod+Shift+F | G, L | Reveals the selected item's file (JPG of a pair) |
| `file.copy_path` | Copy file path | Mod+Shift+C | G, L | Copies the absolute path of that file |

## Changed actions

| Action id | Change |
|-----------|--------|
| `help.shortcuts` (? / F1) | Unchanged keys. The quick sheet gains the footer "Full list and search: Help ▸ Keyboard Shortcuts (Mod+/)" |
| `zoom.in` / `zoom.out` (+ / −, L) | Step from the current scale (which may be any value after a gesture) to the next stop: fit → 50 % → 75 % → 100 % → 200 %, skipping stops not larger than fit |
| `zoom.toggle` (Z, L) | Unchanged: fit ↔ 100 % at the pointer. From any other scale it goes to fit |

## Menus

- **File**: Open folder… · Open Recent ▸ (up to 10 folders, separator, Clear list) · separator ·
  Show in Finder/Explorer/File Manager · Copy file path.
- **View**: (existing entries) · separator · Photo info · Full screen · Hide menu and status bar.
- **Cull**: (existing entries) · Next unmarked photo · Previous unmarked photo.
- **Help**: Keyboard Shortcuts · Show shortcut sheet (? / F1) · Quick Start · separator · About
  LAICA.

Every entry shows its key (FR-001).

## Rules (additions)

- Shortcuts are dispatched only for key events aimed at the main window or its modal dialogs, and
  never while a text field has focus. The shortcut reference window's search field therefore
  receives normal typing; Escape closes the reference window when it has focus.
- `/` in Mod+/ is matched by the physical key that types `/` on the current layout (e.g.
  Shift+7 on German layouts), like the digit shortcuts.
- `Tab` is claimed in contexts G and L, so it never moves keyboard focus there. In dialogs it
  keeps its normal meaning.
- `N`, `I`, `F` and `Tab` are new single-key bindings; none was bound before in G or L.
