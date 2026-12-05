# Contract: Status Bar (feature 008)

From left to right, the right side of the status bar holds these items. The first two are new.

| Item | Shown text | Box (click or key) | Hidden when |
|------|-----------|--------------------|-------------|
| **View** (new) | "▦ Gallery · 256 px", "▦ Groups · 256 px", "◻ Large view · 100 %" / "· Fit", "⊞ Compare" | View mode (gallery / group gallery, group bands, sort order), thumbnail size slider (gallery only), type badges, key hints; `Mod+Shift+V` | No folder open |
| **Filter** (new) | "⏷ ✕ · ≥ 3★ · HDR · dog + Anna" for the active filters; dim "⏷ All" when none | Chips: Kept / Rejected / Unmarked / Unrated / ★ minimum / types / Suggested; the person / object filter with its remove button; "Clear all"; `Mod+Shift+K` | No folder open |
| Background work | (unchanged) | (unchanged); `Mod+Shift+J` | Nothing running or waiting |
| Folder | (unchanged) | (unchanged); `Mod+Shift+L` | — |
| Culling progress | (unchanged) | (unchanged); `Mod+Shift+I` | — |

- **Updates**: the items update immediately on a view, size or filter change, from keys, menus or
  the boxes.
- **Boxes**: one box is open at a time. It closes on a click outside or on Escape. Its controls
  change the view or filter at once, with the same effect as the keys.
- **Sidebar**: it keeps Group, People, Type (with subjects), Histogram and Photo. Filter and View
  are gone.
