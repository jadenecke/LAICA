# Contract: comparison grid size

- Sizes: 1, 2, 4, 6, 9, 12, 16 (`GRID_SIZES`); default and memory: preference `compare.grid`.
- `layout(n_shown, width, height, aspect) -> (cols, rows)`: among cols in 1..n, rows = ceil(n /
  cols), choose the largest photo area at the photos' median aspect (rotations / crops included).
- Paging: `first` moves by the grid size; PageDown / PageUp / Home / End as today; the focused photo
  stays on the page after a size change (the page starts at the multiple of the size before it).
- Fewer photos left than the size: the shown ones fill the space (as today with one or two).
- Previews: cells ≤ 512 px wide use the gallery thumbnail first, then the large preview.
- Controls: top bar "− n +" (click) and Alt+Minus / Alt+Plus; Minus / Plus / Z keep zooming the
  focused photo; zoom, link zoom, keep, remove, ratings unchanged.
