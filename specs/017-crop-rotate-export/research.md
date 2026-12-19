# Research: feature 017

## R1 — Cause of slow decisions (US7)

- **Decision**: Fixed before this feature (`267f83b`): heading counts once per rebuild, face
  settings in memory, folder counts memoised, marks / ratings through the ordered background writer,
  folder keys memoised.
- **Measured** (offscreen, synthetic): decision write in an anonymous dataset of 8,000 photos and
  ~300 MB thumbnails, three processes writing thumbnails: 1.8 ms median, 13 ms max on the internal
  SSD (rollback journal); 0.8 ms with WAL. The UI path with 8,000 suggested photos: 130 s per
  decision (quadratic heading count) → 0.14–0.37 s after the fix.
- **Alternatives**: WAL in anonymous datasets (rejected: companion files next to the dataset after a
  crash break the one-file guarantee of 013, and the measured gain is ~1 ms); batching thumbnail
  writes (not needed once decisions do not wait for the store).

## R2 — Where the edit lives

- **Decision**: catalog table `item_edit`, keyed by (folder, base key), no signature: the edit
  belongs to the photo, not to one version of its file.
- **Rationale**: never write into photo folders (constitution, CLAUDE.md); anonymous datasets get it
  for free (same store class); additive table keeps older LAICA versions read-write (015 practice).
- **Alternatives**: EXIF orientation in the files (forbidden); sidecars in the photo folder
  (forbidden); a column on `item` (works, but a table keeps edits separate from scan rows and
  avoids rewriting `item` on every rescan).

## R3 — Crop coordinates

- **Decision**: fractions (0–1) of the **displayed** picture (EXIF orientation and user turns
  applied). Turning a photo turns the rectangle (`edits.rotate`).
- **Rationale**: what the user drew stays exact on any preview size; independent of the source
  (JPEG, RAW preview, developed RAW) as long as they show the same picture.
- **Sidecar conversion**: Adobe's `crs:CropLeft/Top/Right/Bottom` refer to the stored pixel array
  before orientation (Adobe SDK community statement; the namespace reference is silent), with
  `tiff:Orientation` giving the orientation. `edits.stored_crop` converts; verified with darktable's
  Lightroom import where available (quickstart Q5), otherwise with a Lightroom user.
- **Alternatives**: pixels of the full image (break when the source size differs, e.g. RAW preview
  vs developed RAW).

## R4 — Cropped image format and source

- **Decision** (user, 2026-12-19): a cropped **JPEG** from the photo's JPEG (Pillow, quality 95,
  4:4:4, ICC profile and EXIF kept, orientation set to 1). RAW-only photos get no picture, only the
  XMP sidecar: LAICA does not develop RAW files.
- **Rationale**: the user develops RAW files in their own program; the JPEG keeps the camera's look.
- **Alternatives**: a PNG with 16-bit RAW development (first plan; dropped by the user), TIFF / DNG,
  darktable-cli rendering.

## R5 — Display of edits

- **Decision**: paint-time transforms. Tiles and the loupe draw the cached preview through
  `edit_view.edited_image` (QImage `transformed` by quarter turns + `copy(rect)`), cached per
  (key, edit) in the existing thumbnail LRU; overlays use one `QTransform` from full-image to view.
- **Rationale**: no re-decoding; previews and the disk cache stay edit-free (analyses use them).
- **Alternatives**: edited thumbnails in the cache (would mix edits into analysis inputs).

## R6 — Comparison grid

- **Decision**: sizes 1, 2, 4, 6, 9, 12, 16; `cols = argmin` of wasted area for the window and the
  photos' median aspect; Alt+Minus / Alt+Plus and a top-bar stepper (Minus / Plus stay photo zoom).
- **Alternatives**: free n (harder to page predictably); Mod+Minus (system zoom on some platforms).

## R7 — Duplicates first

- **Decision**: two hashing stages — size candidates right after the metadata pass, grid
  candidates after the descriptors; other analyses start when both are done; duplicates (copies whose
  COPY suggestion is not taken back) are excluded until taken back or detection is off.
- **Rationale**: descriptors are the grid candidates' input and grouping's; they are cheap
  (thumbnail-based). Hashing reads whole files, so size candidates go first while descriptors are
  computed from thumbnails in parallel lanes.
- **Alternatives**: hash every photo first (reads the whole folder before any analysis: hours on a
  500 GB USB folder).

## R8 — Flat export

- **Decision**: one `ExportFolder` with name `""` (the target); stack sub-folders dropped; names
  unique by the existing clash suffix.
- **Alternatives**: keep stack sub-folders (contradicts "all images into one folder").
