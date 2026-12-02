# Contract: Pointer Input (feature 003 additions)

Extends feature 002's [pointer-input.md](../../002-help-zoom-qol/contracts/pointer-input.md).
Research: G8, G10.

## Gallery: drag and drop between groups

| Gesture | Result |
|---------|--------|
| Drag selected photos, drop on a photo | Photos move into that photo's group (US2-3) |
| Drop on the boundary between two groups (gap between the cells, or the outer quarter of a boundary cell facing the other group) | Photos form a new group at that place |
| Drop on the dragged photos' own group | No change |
| Drag a group by its name (band title, or the header in the group gallery) onto a photo or header of another group | The two groups merge (one undoable step; names follow the merge rule) |
| Drag files from the system file manager | Opens the folder (unchanged, feature 001) |
| Esc during a drag | Cancels |
| Right-click a photo | Selects it (unless it is part of the selection) and opens a menu: large view, compare, keep / reject / clear, rate, the group actions (merge selected groups, new group from selection, merge next / previous, split, move, rename, reject unmarked / whole group), show in file manager, copy path; each entry shows its key and is disabled where it does not apply |

A drop indicator shows the target: the target group's band brightens, or a vertical accent line
marks "new group here". Every drop is one undoable `GroupingChange`. Dragging starts after the
platform drag distance, so clicks and rubber-band selection keep working.

## Gallery: group names

| Gesture | Result |
|---------|--------|
| Double-click a group's name (band title, or group-gallery header) | Rename in place: a name field opens over the name |
| Double-click elsewhere on a photo | Large view (new in feature 003; before, double-click did nothing in the gallery) |

## Comparison view

| Input | At fit | Zoomed in |
|-------|--------|-----------|
| Mouse wheel | Slide one page per notch | Slide one page per notch |
| Mod + wheel | Zoom all photos at the pointer | Zoom |
| Trackpad two-finger swipe | Slide (≥ 120 px horizontal or vertical per page) | Pan all photos |
| Pinch | Zoom all photos at the fingers | Zoom |
| Click | Focus that photo | Focus |
| Double-click | Zoom fit ↔ 100 % at the point | Back to fit |
| Drag | — | Pan all photos |

Zoom is synchronised: one scale (relative to full size) and relative centre for all tiles, each
clamped to its own photo (data-model.md ComparisonSession.view).
