# Feature Specification: Rotate, crop, flat export, larger comparison, duplicates first

**Feature Branch**: `017-crop-rotate-export`

**Created**: 2026-12-19

**Status**: Draft

**Input**: User request: "please implement a rotation feature to rotate the image and also a feature
to crop the image. the export should then export the full size and the cropped image with the
croped one having a _crop at the end of the name. Also implement a feature that the export is flat,
i.e. not one folder per group but all images into one folder, regardless of group. Next, when in
compare mode, eneable a zoom feature to show more than four images at the same time, like the one
for the regular gallery. Also when using the anonymous gallery […] when the database gets large
(i.e. at the moment 300MB on one of my cases, 8000 images) transactions become very slow, e.g. for
star rating or keep/reject takes sometimes half a second or so to respond. Finally, the duplicate
check should be the first check (after meta data) to run and images marked duplicates should also
not be analyzed further (i.e. faces, description, sharpness, panorama, etc.) only once they are
marked as not duplicates, they should be analyzed further."

## Clarifications

### Session 2026-12-19

- Q: Which rotation? → A: 90° steps only (no free straightening).
- Q: What does the export write for a photo that is rotated but not cropped? → A: Nothing extra;
  the rotation only changes how LAICA shows the photo. (A crop still applies the rotation.)
- Q: What is the cropped image? → A: A cropped **JPEG** (`<name>_crop.jpg`) made from the photo's
  JPEG, plus an **XMP sidecar** with the crop next to an exported RAW file. A RAW-only photo gets
  the sidecar only; LAICA does not develop RAW files. (Tested: Affinity Photo reads rating and title
  from such a sidecar but ignores the crop; Lightroom and darktable apply it.) First planned as a
  PNG with RAW development; changed by the user on 2026-12-19.
- Q: Slow decisions — measured cause? → A: Not the database: the "Suggested to remove" headings
  were counted once per photo (quadratic). Fixed separately before this feature (commit `267f83b`,
  branch `fix-section-counts`: 130 s → 0.14–0.37 s per decision with 8,000 suggested photos;
  writes moved off the window's thread). This feature keeps a latency budget and a test for it.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Rotate a photo (Priority: P1)

A photographer sees a photo the camera stored sideways and turns it a quarter turn with one key.
The gallery, the large view and the comparison show it turned from then on, also after reopening
the folder. Undo turns it back.

**Why this priority**: Wrongly oriented photos slow down judging; the most common edit.

**Independent Test**: Rotate a photo in the gallery; its tile becomes portrait; reopen the folder;
it is still rotated; undo restores it.

**Acceptance Scenarios**:

1. **Given** a selected photo, **When** the user presses rotate right (or left), **Then** it turns
   90° clockwise (counter-clockwise) everywhere LAICA shows it, within 100 ms.
2. **Given** several selected photos, **When** the user rotates, **Then** all turn, as one undo step.
3. **Given** a rotated photo, **When** the folder is reopened, **Then** the rotation is kept;
   **and** the photo's files are never changed.
4. **Given** face or subject frames or the sharpness mask, **When** shown on a rotated photo,
   **Then** they turn with it.

---

### User Story 2 - Crop a photo (Priority: P1)

In the large view the user opens the crop tool, drags a frame (free or with a fixed aspect ratio),
and applies it. LAICA shows the photo cropped from then on; the crop can be changed or removed later.

**Why this priority**: Requested; decides how a photo will be used.

**Independent Test**: Crop a photo; the large view and the tile show the crop; reopen the tool;
the whole photo is shown with the frame; remove the crop; the whole photo is back.

**Acceptance Scenarios**:

1. **Given** the large view, **When** the user opens the crop tool, **Then** the whole photo is
   shown with a frame that can be moved and resized by mouse and keys, with a choice of aspect ratio
   (original, free, 1:1, 4:3, 3:2, 16:9, 5:4) and portrait / landscape.
2. **Given** a frame, **When** the user applies it, **Then** the photo shows cropped in the gallery,
   the large view and the comparison; zoom and 100 % refer to the cropped picture.
3. **Given** a crop, **When** the user rotates the photo, **Then** the crop turns with it.
4. **Given** the crop tool, **When** the user cancels, **Then** nothing changes; **When** the user
   resets, **Then** the crop is removed. Applying and removing are undoable.
5. **Given** a frame smaller than 32 px on its short side (of the full image), **Then** it cannot
   be applied.

---

### User Story 3 - Export the cropped picture too (Priority: P1)

On Finish, a cropped photo is exported as before (its original files, unchanged), plus a cropped
JPEG named `<name>_crop.jpg` next to them when the photo has a JPEG; an exported RAW file gets an
XMP sidecar with the crop and rotation, so Lightroom or darktable open it cropped.

**Why this priority**: The point of cropping in LAICA.

**Independent Test**: Crop a JPEG+RAW photo and a RAW-only photo, keep both, Finish; the target
holds both originals unchanged, one `_crop.jpg` (for the JPEG+RAW photo) and two `.xmp` files.

**Acceptance Scenarios**:

1. **Given** a kept, cropped photo, **When** it is exported, **Then** its files are moved as before
   **and**, if it has a JPEG, `<JPEG name>_crop.jpg` is written next to them (the name follows the
   exported JPEG's name, including the date-number prefix and clash suffixes).
2. **Given** the photo has a JPEG, **Then** the cropped JPEG is made from the full JPEG (high
   quality, colour profile and EXIF kept, orientation upright); **given** it is RAW-only, **Then**
   no picture is written (the sidecar only; RAW files are not developed).
3. **Given** the photo has a RAW file, **Then** `<RAW name without extension>.xmp` is written next
   to it with the crop, the orientation and the rating, unless a file of that name is already in
   the target (then the sidecar is skipped and the overview says so).
4. **Given** a rotated but uncropped photo, **Then** nothing extra is written.
5. **Given** the export overview, **Then** it lists how many cropped images and sidecars will be
   written and their estimated size; the free-space check includes them.
6. **Given** writing the cropped JPEG fails, **Then** the photo's originals are still exported, the
   failure is reported per photo, and no partial file is left behind.

---

### User Story 4 - Flat export (Priority: P2)

The user chooses in the Finish dialog that all kept photos go directly into the export folder,
without group or stack sub-folders. The choice is remembered.

**Why this priority**: Requested; some workflows import one folder.

**Independent Test**: Turn on "All into one folder", Finish; the target holds only files, no
sub-folders; names are unique.

**Acceptance Scenarios**:

1. **Given** "All into one folder" on, **When** the plan is shown, **Then** every kept photo goes
   into the export folder itself, in gallery order, with unique names (clash suffixes as today),
   including the cropped JPEGs and sidecars.
2. **Given** the switch is off, **Then** the export is as today (one folder per group, Singles,
   stack sub-folders).
3. **Given** the date-number prefix on, **Then** numbering runs over all exported photos.

---

### User Story 5 - More photos in the comparison (Priority: P2)

In the comparison the user shows more than four photos at once (up to 16), stepping the grid size
with keys or a slider like the gallery's thumbnail size.

**Why this priority**: Requested; picking from large groups needs an overview.

**Independent Test**: Open a comparison of a group of 12; switch to 12 per page; all 12 are shown;
keep / remove / zoom still work on the focused photo.

**Acceptance Scenarios**:

1. **Given** the comparison, **When** the user steps the grid larger / smaller, **Then** it shows
   1, 2, 4, 6, 9, 12 or 16 photos per page, laid out to use the window best.
2. **Given** a grid size, **Then** paging, focus, keep, remove, rating and zoom work as with four;
   the choice is remembered.
3. **Given** fewer photos than the grid size, **Then** the remaining photos are shown larger.

---

### User Story 6 - Duplicates first, not analysed (Priority: P2)

After the photo details are read, the duplicate check runs before faces, subjects, sharpness,
descriptions and panorama checks. Photos found to be exact duplicates are not analysed further
until the user says they are not duplicates (takes the suggestion back).

**Why this priority**: Saves analysis time on large folders with copies.

**Independent Test**: Open a folder with a duplicate pair; the duplicate check finishes before any
face / quality job starts; the copy gets no faces, quality, subjects or description; take the
"Duplicate" suggestion back; it is analysed.

**Acceptance Scenarios**:

1. **Given** a folder opened, **When** the details are read, **Then** duplicate candidates from file
   sizes are hashed first; candidates that need the colour grids follow right after those, and no
   face, subject, sharpness, description or panorama job starts before the duplicate check is done.
2. **Given** a photo is suggested as a duplicate, **Then** no face, subject, sharpness, description
   or panorama analysis runs for it (earlier stored results stay and are shown).
3. **Given** the user takes the duplicate suggestion back, or turns duplicate detection off,
   **Then** the photo is analysed like any other.
4. **Given** the original of a set, **Then** it is analysed normally.

---

### User Story 7 - Decisions stay instant in large folders (Priority: P3)

Keep, Reject, Clear and star ratings respond at once in folders of 8,000 photos, in normal and
anonymous mode, also on a USB drive.

**Why this priority**: Already fixed before the feature (Clarifications); kept as a budget and a test.

**Independent Test**: The performance test with 8,000 photos (all suggested) measures a decision.

**Acceptance Scenarios**:

1. **Given** 8,000 photos with up to 8,000 suggestions, **When** the user decides, **Then** the
   window responds in under 100 ms for 1,000 suggestions and under 400 ms in the extreme case.
2. **Given** the decision write to the disk is slow, **Then** the window does not wait for it.

### Edge Cases

- A photo's files change on disk (new signature): its rotation and crop stay (they belong to the
  photo, not to a file version); if its image size changes, the crop is kept as fractions.
- A closed stack's tile: rotation and crop apply to the shown frame only.
- Rotating a photo with EXIF orientation: the user rotation is added on top of it.
- RAW-only photo: only the sidecar; programs that ignore the sidecar's crop open it uncropped.
- An exported `_crop.jpg` or `.xmp` name already exists in the target: a clash suffix is added for
  the JPEG; the sidecar is skipped (it must keep the RAW's name to be found).
- Anonymous mode: rotation and crop are stored in the dataset only.
- Undo after Finish: as today, moved files are not undone.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Users MUST be able to rotate the selected photos by 90° clockwise and
  counter-clockwise with one key each; multiple photos as one undo step.
- **FR-002**: Rotation and crop MUST be stored in LAICA's catalog (or the anonymous dataset), never
  in the photo files.
- **FR-003**: Every place LAICA shows a photo (gallery tile and its layout, large view, comparison,
  group gallery, people windows' photo views where whole photos are shown) MUST show rotation and
  crop; overlays (face and object frames, subject outline, sharpness mask) MUST follow them.
- **FR-004**: The crop tool MUST offer moving / resizing by mouse and keys, aspect ratios (original,
  free, 1:1, 4:3, 3:2, 16:9, 5:4), portrait / landscape, apply, cancel and reset.
- **FR-005**: Analyses (faces, quality, subjects, descriptions, duplicates, panoramas) MUST keep
  working on the whole, unrotated image.
- **FR-006**: The export MUST write `<JPEG name>_crop.jpg` for each kept cropped photo that has a
  JPEG, next to its files, made from that JPEG with rotation and crop applied, the colour profile
  and EXIF kept and the orientation set upright. RAW files MUST NOT be developed.
- **FR-007**: The export MUST write an XMP sidecar `<RAW name>.xmp` for each kept cropped photo
  with a RAW file (crop in Camera Raw settings, orientation, rating); never overwrite a file.
- **FR-008**: The Finish dialog MUST offer "All into one folder" (remembered preference): no group
  or stack sub-folders, unique names in the target.
- **FR-009**: The comparison MUST show 1, 2, 4, 6, 9, 12 or 16 photos per page, chosen with keys and
  a control in its top bar; the choice is remembered.
- **FR-010**: After the metadata pass, the duplicate check MUST run before faces, subjects, quality,
  descriptions and panorama shifts; photos suggested as duplicates MUST be excluded from those until
  the suggestion is taken back or duplicate detection is off.
- **FR-011**: Every new action MUST have a shortcut in the registry and appear in the key hints,
  the shortcut reference and the Quick Start text.
- **FR-012**: A decision (mark or rating) MUST NOT wait for the disk, and MUST meet the latency
  budget of US7.

### Key Entities

- **Photo edit**: per photo — quarter turns (0–3) and an optional crop rectangle (fractions of the
  displayed, EXIF-oriented and user-rotated picture).
- **Export extras**: per exported photo — the planned `_crop.jpg` name and the sidecar name.
- **Comparison grid size**: 1–16 photos per page (preference).

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Rotating a photo updates its tile and the large view within 100 ms.
- **SC-002**: A cropped photo's JPEG has exactly the crop's pixel size (±1 px) at full resolution.
- **SC-003**: Lightroom-compatible readers (darktable's import or Lightroom) open the exported RAW
  cropped as in LAICA (manual check).
- **SC-004**: A flat export of 500 photos produces no sub-folder and no overwritten file.
- **SC-005**: The comparison at 16 per page pages through 100 photos at the same speed as at 4
  (no photo slower than 300 ms to appear from cached previews).
- **SC-006**: On a folder with N exact duplicates, analysis jobs run for N fewer photos; the
  duplicate check finishes before the first face / quality job starts.
- **SC-007**: Decision latency meets US7 in the performance test.

## Assumptions

- Rotation is in 90° steps; free straightening is out of scope.
- The cropped JPEG is the only rendered output; PNG / TIFF / DNG crops are not made, and RAW files
  are not developed (a RAW-only photo is cropped through its sidecar only).
- The sidecar follows Adobe's Camera Raw XMP fields; programs that ignore them (Affinity, probably
  Luminar Neo) open the RAW uncropped.
- Descriptors (the colour grids) are still computed for every photo: they are the duplicate check's
  input and the grouping's.
