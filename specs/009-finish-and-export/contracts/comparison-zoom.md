# Contract: Comparison Zoom (feature 009)

Replaces the "Comparison view" zoom rows of
`specs/003-photo-groups/contracts/pointer-input.md`. Sliding, clicking and focus are unchanged.

## Link zoom off (default)

| Input | Result |
|-------|--------|
| Mod + wheel, pinch | Zoom **the photo under the pointer**, at the pointer |
| Double-click | That photo: fit ↔ 100 % at the point |
| Drag, two-finger swipe while that photo is zoomed | Pan that photo |
| Two-finger swipe over a photo at fit | Slide (unchanged) |
| `Z`, `Plus`, `Minus` | Zoom the focused photo |

Each photo keeps its own zoom while it stays among the candidates. A photo that slides into a
slot starts at fit.

## Link zoom on (`L`, menu "Link zoom")

- Today's behaviour: one scale (relative to full size) and one relative centre for all photos,
  each clamped to its own photo.
- Switching it on gives all photos the focused photo's zoom.
- The choice is remembered (preference `compare.link_zoom`).

The key labels in the shortcut reference read "(focused photo)" or "(all photos)" according to
the switch.
