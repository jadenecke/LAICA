# Contract: photo edits and their display

## Geometry (`core/edits.py`, pure)

- Displayed picture = stored image → EXIF orientation → `turns` × 90° clockwise → crop.
- `rotate(edit, +1 | -1) -> PhotoEdit`: turns mod 4; the crop rectangle turns with the picture
  (clockwise: `(x, y, w, h) → (1 - y - h, x, h, w)`; counter-clockwise inverse). Four turns are the
  identity (property test).
- `display_size(w, h, orientation, edit) -> (W, H)` of the cropped displayed picture (layout,
  zoom 100 %).
- `crop_pixels(edit, W0, H0) -> (left, top, right, bottom)` in the uncropped displayed picture of
  size W0 × H0; rounding to whole pixels, never outside.
- `full_to_view(edit, orientation, w, h) -> affine 3×3` mapping stored-image pixels to the cropped
  displayed picture (overlays: face boxes, object frames, subject outline, sharpness mask).
- `stored_crop(edit, orientation) -> (left, top, right, bottom, xmp_orientation)`: the crop in the
  stored frame (fractions) and the combined orientation (EXIF ⊕ turns) for the sidecar.
- `constrain(rect, ratio | None, min_frac) -> CropRect`: keeps a ratio (of the displayed picture's
  pixels) and the minimum size; clamps into [0, 1].

## Display

| Place | Shows | Overlays |
|-------|-------|----------|
| Gallery tile, group gallery, stacks | edited thumbnail; cell width from `display_size` | badges unchanged |
| Large view | edited preview; fit / 100 % / zoom refer to the cropped picture | faces, objects, subject, sharpness mask via `full_to_view` |
| Crop tool | uncropped displayed picture (turns applied), dim outside the frame | none |
| Comparison | edited preview, per-photo and linked zoom on the cropped picture | sharpness mask |

The thumbnail cache and previews stay unedited (analyses read them).

## Storage and undo

- One `EditChange` per user action (all selected photos); written through the persist queue
  (`SessionStore.save_edits`); undo / redo restore exact before / after values.
- A closed stack's tile edits its shown frame only.
