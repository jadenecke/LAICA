# Contract: Exact Duplicates (feature 015)

## Candidates (`core/duplicates.candidates`)
- JPEGs of exactly the same size (byte copies). Not RAW sizes: uncompressed RAW files of one camera
  all have the same size.
- Photos with known image dimensions, bucketed by `{width, height}` (orientation ignored), whose
  8 × 8 colour grids — turned back to the stored orientation — differ by at most `GRID_DIFF` on
  average (prefiltered by a 64-bit grid hash, `GRID_BITS`). No file is read.

## Content hash (`decode_pool.content_hash_task`)
- JPEG: full decode with Pillow (no draft, no orientation applied); SHA-256 over mode, size and
  pixel bytes.
- RAW: rawpy `raw_image_visible` (sensor data) and its shape; SHA-256.
- Stored per (item, kind) with the item's file signature; unreadable → no hash (never a duplicate).

## Confirmation and original
- Two photos are the same picture when every kind of file both have (RAW, JPEG) has an equal hash,
  and they share at least one kind. (A camera bracket of one exposure — film simulations, white
  balance — has equal RAW data but different JPEGs: not a duplicate; found in `testdata/mixed`.)
- Original = most complete: (number of image files, has RAW, capture time not a fallback, number of
  known camera fields) — the largest wins; among equally complete copies the earliest file date
  (copies are made later), then the opened folder's own photos / folder order, then the file name.
- Every other member: `copy_of[member] = original`.

## Suggestion
- `Reason.COPY`, heading "Duplicate", first in the section order; hit text "same picture as
  <display name of the original>"; obeys the suggestion level and the per-reason switch; answers
  stored like other suggestions.
