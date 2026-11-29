# Feature Specification: Core Culling Gallery

**Feature Branch**: `001-core-culling-gallery`

**Created**: 2026-11-29

**Status**: Draft

**Input**: User description: "core culling functionality with jpg+raw pairs shown in a gallery with adjustable size, lodaing a folder keyboard keep/reject, and the finalize overview. Also a star rating mechanism with keyboard ratings"

## Clarifications

### Session 2026-11-29

- Q: When a photo exists as both a JPG and a RAW, should you be able to delete just one of the two
  files and keep the other, or does reject always remove both? → A: Reject applies to the whole
  pair, but the finalize overview lets the user untick single files (e.g. keep the RAW).
- Q: Should the large view let you zoom in to 100% (actual pixels) to check sharpness? → A: Yes.
  Zoom steps are fit-to-window, 50%, 75% and 100%; 50% and 75% are offered only when they are
  larger than fit-to-window. The best available preview is used. An optional setting (off by
  default) processes the full RAW when its built-in preview is too small for true 100%.
- Q: If you open a folder you culled before, but it now sits at a different path, should your
  earlier marks and ratings come back? → A: Yes, after asking. A moved folder is recognised by an
  EXIF-based fingerprint of its photos, and the user is asked whether to restore the earlier marks.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Load a folder and browse it as paired items (Priority: P1)

A photographer opens a folder from a shoot. The application shows every photo as one gallery
item, with each JPG and its matching RAW combined into a single item. The photographer can make
the thumbnails bigger or smaller to see more photos or more detail, and move through the gallery
with the keyboard.

**Why this priority**: Nothing else works without loading and seeing the photos. Treating each
JPG+RAW pair as one item is the base for every later decision.

**Independent Test**: Open a folder holding JPG-only, RAW-only and JPG+RAW files. Check that each
exposure appears exactly once, that paired items are marked as pairs, that thumbnail size can be
changed, and that arrow keys move the selection.

**Acceptance Scenarios**:

1. **Given** a folder holding `IMG_0001.JPG` and `IMG_0001.CR3`, **When** the user opens the
   folder, **Then** the gallery shows one item for `IMG_0001` that is marked as JPG+RAW.
2. **Given** a folder holding a RAW file with no matching JPG, **When** it is loaded, **Then** the
   item appears once and is marked as RAW only. A JPG without a RAW is likewise marked as JPG only.
3. **Given** a loaded gallery, **When** the user enlarges or shrinks the thumbnails with the size
   control or its keyboard shortcuts, **Then** the thumbnails resize right away, the selected item
   stays visible, and the chosen size is remembered next time.
4. **Given** a loaded gallery, **When** the user presses the arrow keys, Home or End, **Then** the
   selection moves accordingly and the gallery scrolls to keep it visible.
5. **Given** a folder with 1,000 items, **When** it is opened, **Then** the first thumbnails are
   visible and browsable before all thumbnails have finished loading.

---

### User Story 2 - Keep or reject with the keyboard (Priority: P1)

While moving through the photos, the photographer marks each item as keep or reject with a
single key press, or clears the mark. The mark applies to the whole item (JPG and RAW together).
After a mark, the selection moves on to the next item so the photographer can keep going without
pausing. Any mark can be undone.

**Why this priority**: Keep/reject is the main culling decision and the most frequent action.

**Independent Test**: Load a folder, mark items using only the keyboard, undo some marks, close
and reopen the folder, and check that all marks are as left and that no file was changed, moved
or deleted.

**Acceptance Scenarios**:

1. **Given** a selected unmarked item, **When** the user presses the keep key, **Then** the item
   shows a keep marker and the selection moves to the next item (if auto-advance is on).
2. **Given** a selected item, **When** the user presses the reject key, **Then** the item shows a
   reject marker, no file on disk is changed, moved or deleted, and the selection moves on (if
   auto-advance is on).
3. **Given** a marked item, **When** the user presses the clear-mark key, **Then** the item is
   unmarked again.
4. **Given** the user just made any mark or rating, **When** they press undo, **Then** the
   previous state is restored; redo applies it again.
5. **Given** a folder with marks, **When** the user closes the application and opens the same
   folder again, **Then** all marks and ratings are restored.
6. **Given** a folder that was culled before and has since been moved, renamed or mounted under a
   different drive, **When** the user opens it at its new path, **Then** the application
   recognises the earlier session and asks whether to restore its marks and ratings; restoring
   applies them to the matching photos, declining starts fresh, and nothing is restored without
   the user's answer.
7. **Given** several selected items, **When** the user presses keep or reject, **Then** the mark
   applies to all selected items.

---

### User Story 3 - Review an item large (Priority: P2)

To judge sharpness and expression, the photographer opens the selected item in a large
single-image view, keeps marking and rating there with the same keys, and returns to the gallery
at the same position.

**Why this priority**: Thumbnails are often too small for the actual decision; without a large
view the culling loop is incomplete. It builds on Stories 1 and 2.

**Independent Test**: Select an item, open the large view, move forward and back, mark items, and
return to the gallery; the selection matches the last item viewed.

**Acceptance Scenarios**:

1. **Given** a selected item in the gallery, **When** the user presses the view key, **Then** the
   item is shown as large as the window allows.
2. **Given** the large view, **When** the user presses next or previous, **Then** the adjacent
   item is shown with no visible wait under normal browsing.
3. **Given** the large view, **When** the user presses keep, reject or a rating key, **Then** the
   same behaviour as in the gallery applies.
4. **Given** the large view, **When** the user presses the view key or Escape, **Then** the gallery
   returns with the last viewed item selected.
5. **Given** the large view at fit-to-window, **When** the user presses the zoom toggle key,
   **Then** the image shows at 100% centred on the mouse pointer (or the image centre if the
   pointer is outside the image); pressing it again returns to fit-to-window.
6. **Given** the large view, **When** the user steps the zoom in and out, **Then** it moves
   through fit-to-window, 50%, 75% and 100%, skipping 50% and 75% when they would be no larger
   than fit-to-window.
7. **Given** a zoomed-in image, **When** the user drags with the mouse or presses Shift+arrow
   keys, **Then** the view pans; **When** the user moves to the next or previous item, **Then**
   the new item opens at the same zoom level and relative position, so a burst can be compared
   for sharpness.
8. **Given** the best available preview is smaller than the photo's full resolution and the
   full-RAW setting is off, **When** the user zooms to 100%, **Then** the preview is shown at its
   own maximum size and a notice says it is not full resolution.
9. **Given** the full-RAW setting is on and the built-in preview is too small, **When** the user
   zooms in, **Then** the preview is shown at once, the full RAW is processed in the background
   with a visible progress indicator, and the view switches to the sharp version when ready
   without changing the zoom or position.

---

### User Story 4 - Star ratings with the keyboard (Priority: P2)

Beyond keep/reject, the photographer gives the best photos 1 to 5 stars using the number keys,
and clears a rating with 0. Ratings are independent of keep/reject.

**Why this priority**: Ratings help rank keepers but are secondary to the keep/reject decision.

**Independent Test**: Rate items with keys 1–5 and 0 in both views, reopen the folder, and check
that ratings persist and are shown on each item.

**Acceptance Scenarios**:

1. **Given** a selected item, **When** the user presses a key from 1 to 5, **Then** the item shows
   that number of stars.
2. **Given** a rated item, **When** the user presses 0, **Then** the rating is removed.
3. **Given** a rated item, **When** the user marks it keep or reject, **Then** its rating is kept
   unchanged.
4. **Given** the gallery, **When** the user filters by minimum rating or by mark (kept, rejected,
   unmarked), **Then** only matching items are shown, and the filter can be cleared with one
   action.

---

### User Story 5 - Finalize with a removal overview (Priority: P1)

When culling is done, the photographer starts the finalize step. An overview lists every file that
will be removed (both JPG and RAW of each rejected item, plus their sidecar files), with counts and
total size. The photographer can look through it, take items out of the removal set, untick
single files of an item to keep them (e.g. keep the RAW of a rejected pair), and then confirm. Only after confirmation are the files moved to the system trash.

**Why this priority**: This is how culling has an effect on disk, and it carries the
constitution's no-silent-deletion guarantee.

**Independent Test**: Reject several items, open finalize, check that the overview lists exactly
the expected files and sizes, un-reject one item from the overview, cancel once (nothing changes),
then confirm and check that exactly the listed files are in the system trash.

**Acceptance Scenarios**:

1. **Given** rejected items, **When** the user opens finalize, **Then** an overview shows each
   rejected item with a thumbnail, every file belonging to it, the total number of items and
   files, and the total size to be freed.
2. **Given** the overview, **When** the user removes an item from the removal set, **Then** it
   becomes unmarked and the totals update.
3. **Given** a rejected JPG+RAW item in the overview, **When** the user unticks its RAW file,
   **Then** only the JPG (and sidecars belonging only to the JPG) stays in the removal set and the
   totals update. After confirming, the RAW stays on disk and the item remains in the gallery as
   RAW only and unmarked.
4. **Given** an item in the overview, **When** the user unticks all of its image files, **Then**
   the item is taken out of the removal set, the same as in scenario 2.
5. **Given** the overview, **When** the user cancels, **Then** no file is removed and all marks
   stay as they were.
6. **Given** the overview, **When** the user confirms, **Then** exactly the ticked files are moved
   to the system trash, and the result reports how many files were removed and any that failed.
7. **Given** there are still unmarked items, **When** the user opens finalize, **Then** the
   overview states how many items are unmarked and that they will stay in place.
8. **Given** no rejected items, **When** the user opens finalize, **Then** the overview states
   that nothing will be removed.
9. **Given** the system trash is not available for the folder (e.g. some network or removable
   drives), **When** the user confirms, **Then** the application states this and asks for a
   separate, explicit confirmation before deleting permanently, or lets the user cancel.

---

### Edge Cases

- A file name exists with different letter case (`img_0001.jpg` and `IMG_0001.CR3`): treated as a
  pair.
- More than one RAW or JPG share a base name (e.g. `IMG_0001.CR3` and `IMG_0001.DNG`): all are
  grouped into one item and all are listed in the finalize overview.
- Sidecar files (e.g. `.xmp`) belonging to an item are removed together with it and listed in the
  overview. A sidecar tied to one file (`IMG_0001.CR3.xmp`) follows that file's tick. A sidecar
  shared by the item (`IMG_0001.xmp`) is removed only if all of the item's image files are
  removed.
- The user unticks a file in the overview and then cancels: nothing changes on disk, and the
  unticked state is not kept; reopening finalize shows all files of rejected items ticked again.
- A file is corrupt or cannot be previewed: the item still appears with a placeholder and can be
  marked; the problem is shown on the item.
- Files are added, removed or renamed in the folder while it is open: the gallery reflects the
  change, and a file missing at finalize time is reported, not silently skipped.
- A file is read-only or locked at finalize: it is reported as failed; the others are processed.
- The folder holds no supported images: a clear message is shown.
- The folder is on a slow or removable drive that disconnects: the application stays responsive
  and reports that the folder is unavailable; marks are not lost.
- Non-image files in the folder are ignored and never removed.

## Requirements *(mandatory)*

### Functional Requirements

**Loading and pairing**

- **FR-001**: Users MUST be able to open a folder via a dialog, a keyboard shortcut and by dropping
  the folder onto the window.
- **FR-002**: The system MUST load supported image files from the top level of the chosen folder.
- **FR-003**: The system MUST combine files with the same base name (ignoring letter case and
  extension) in the same folder into one item, and MUST mark each item as JPG+RAW, RAW only or JPG
  only.
- **FR-004**: The system MUST support JPEG and the common camera RAW formats (at least Canon CR2/CR3,
  Nikon NEF, Sony ARW, Fujifilm RAF, Olympus/OM ORF, Panasonic RW2, Pentax PEF and DNG).
- **FR-005**: The system MUST order items by capture time by default, with file name as an
  alternative order.
- **FR-006**: The system MUST show items as soon as they are found and fill in thumbnails in the
  background, without blocking navigation.

**Gallery**

- **FR-007**: Users MUST be able to change thumbnail size continuously with a size control and in
  steps with keyboard shortcuts; the size MUST be remembered between sessions.
- **FR-008**: Each item MUST show its mark (keep, reject, none), its star rating and its pair type
  in a way that is readable at every thumbnail size without hiding the image.
- **FR-009**: Users MUST be able to move the selection with arrow keys, Home/End and Page Up/Down,
  and to select several items with the usual modifier keys and mouse.
- **FR-010**: Users MUST be able to open a large single-item view of the selected item and leave it
  again with the keyboard, returning to the same position in the gallery.
- **FR-010a**: In the large view, users MUST be able to toggle between fit-to-window and 100% with
  one key, and step through the zoom levels fit-to-window, 50%, 75% and 100% with zoom-in and
  zoom-out keys. 50% and 75% MUST be offered only when larger than fit-to-window. Zoom is relative
  to the photo's full resolution.
- **FR-010b**: When zoomed in, users MUST be able to pan by mouse drag and Shift+arrow keys. Moving
  to another item MUST keep the zoom level and relative position.
- **FR-010c**: The large view MUST use the best available image source: the paired JPG, otherwise
  the largest preview built into the RAW. When the shown image is smaller than full resolution, a
  notice MUST say so.
- **FR-010d**: A setting "Process full RAW for zoom" (off by default) MUST let the user turn on full
  RAW processing when the built-in preview is too small for the chosen zoom. Processing MUST run in
  the background, show progress, and never block navigation or marking; moving to another item
  MUST cancel it. The setting MUST be remembered between sessions.
- **FR-010e**: The application MUST provide a settings screen, reachable via menu and keyboard
  shortcut, that holds at least the full-RAW zoom setting and the auto-advance setting.

**Decisions**

- **FR-011**: Users MUST be able to mark the selected item(s) keep, reject or unmarked with single
  key presses, in both the gallery and the large view.
- **FR-012**: Users MUST be able to set a rating of 1–5 stars with keys 1–5 and clear it with 0, in
  both views. Ratings MUST be independent of keep/reject.
- **FR-013**: A mark or rating MUST apply to every file of the item. In the finalize overview, all
  files of a rejected item MUST be ticked for removal by default; only the user can untick
  individual files there (FR-024).
- **FR-014**: After a keep or reject, the selection MUST advance to the next item; users MUST be
  able to turn this auto-advance off.
- **FR-015**: Every mark and rating change MUST be undoable and redoable.
- **FR-016**: Marking an item reject MUST NOT change, move or delete any file.
- **FR-017**: Marks and ratings MUST be saved automatically and restored when the same folder is
  opened again, including after an unexpected exit.
- **FR-017a**: Each item MUST have a photo fingerprint built from its EXIF data: camera body serial
  number (where present), capture time including sub-seconds, and image or shutter count (where
  present). The file name is used only to tell apart photos whose EXIF values are identical, so a
  match still works after files were renamed. If an item has no usable EXIF, its fingerprint falls
  back to file name plus file size.
- **FR-017b**: When a folder with no stored session is opened, the system MUST compare its
  fingerprints with earlier sessions. If at least 90% of the new folder's items match one earlier
  session, the user MUST be asked whether to restore that session's marks and ratings, with the
  earlier folder location, its date and the number of matching photos shown.
- **FR-017c**: On restore, marks and ratings MUST be applied only to matching items; non-matching
  items start unmarked. The restore MUST be undoable in one step. On decline, the folder starts
  fresh and the user is not asked again for that folder.
- **FR-018**: The system MUST NOT modify the original image files.
- **FR-019**: Users MUST be able to filter the gallery by mark and by minimum rating, and to clear
  the filter with one action.
- **FR-020**: The interface MUST show how many items are kept, rejected and unmarked.

**Finalize**

- **FR-021**: Users MUST be able to start finalize at any time via a menu entry and a keyboard
  shortcut.
- **FR-022**: Before anything is removed, the system MUST show an overview listing every file that
  will be removed, grouped by item with a thumbnail, with the number of items, number of files and
  total size.
- **FR-023**: The overview MUST state how many items are unmarked and that they stay in place.
- **FR-024**: Users MUST be able to take whole items out of the removal set in the overview, untick
  and re-tick individual files of an item (with the keyboard and the mouse), and cancel finalize
  with no change on disk. Totals MUST always reflect the ticked files only. An item whose image
  files are all unticked is taken out of the removal set and unmarked.
- **FR-024a**: After finalize, an item that still has files on disk MUST stay in the gallery with
  its pair type updated (e.g. JPG+RAW → RAW only) and its mark reset to unmarked; its rating MUST
  be kept.
- **FR-025**: Files MUST be removed only after explicit confirmation in the overview, and MUST be
  moved to the system trash/recycle bin.
- **FR-026**: If the trash is not available, the system MUST ask for a separate, explicit
  confirmation before permanent deletion, or let the user cancel.
- **FR-027**: After finalize, the system MUST report how many files were removed and list any that
  could not be removed with the reason.
- **FR-028**: Finalize MUST only remove the files of rejected items. Kept and unmarked files MUST
  stay where they are, unchanged and not moved.

**Keyboard and responsiveness**

- **FR-029**: Every action in this feature (open folder, navigate, resize, open/close large view,
  keep, reject, clear, rate, undo/redo, filter, finalize, confirm/cancel) MUST have a keyboard
  shortcut, and a shortcut overview MUST be available with one key.
- **FR-030**: The application MUST stay responsive to input while loading, generating thumbnails
  and finalizing.
- **FR-031**: The feature MUST work fully offline and MUST NOT send any data off the machine.

**Default shortcuts** (customisation is out of scope for this feature)

| Action | Key |
|--------|-----|
| Keep | P |
| Reject | X |
| Clear mark | U |
| Rate 1–5 / clear rating | 1–5 / 0 |
| Large view on/off | Enter or Space; Escape to leave |
| Thumbnail size smaller / larger | − / + (in the gallery) |
| Zoom toggle fit ↔ 100% | Z (large view) |
| Zoom out / in by one step | − / + (large view) |
| Pan when zoomed | Shift+arrow keys or mouse drag |
| Settings | Ctrl/Cmd+, |
| Undo / Redo | Ctrl/Cmd+Z / Ctrl/Cmd+Shift+Z |
| Open folder | Ctrl/Cmd+O |
| Finalize | Ctrl/Cmd+Enter |
| Shortcut overview | ? |

### Key Entities

- **Folder session**: an opened folder and the culling state stored for it (marks, ratings,
  preferred order, last position). Restored when the folder is opened again, or offered for
  restore when the same photos are found at a new path (FR-017b).
- **Item**: one exposure as shown in the gallery. Has a base name, capture time, pair type
  (JPG+RAW, RAW only, JPG only), mark (keep, reject, none), rating (0–5), a photo fingerprint
  (FR-017a) and a list of files.
- **File**: one file on disk belonging to an item (JPG, RAW or sidecar), with name, type and size.
- **Removal set**: the items and files listed in the finalize overview, each file ticked or
  unticked, with counts and total size of the ticked files.
- **Decision history**: the ordered list of mark and rating changes, used for undo and redo.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: On a typical mid-range laptop without a dedicated GPU, a user can start browsing a
  folder of 1,000 JPG+RAW pairs within 3 seconds of opening it.
- **SC-002**: Moving to the next item, in the gallery or large view, shows it in under 100 ms
  during normal browsing. This also holds when zoomed in, using the best available preview; full
  RAW processing (FR-010d) is outside this budget.
- **SC-002a**: Switching zoom level on an already loaded item takes effect in under 100 ms.
- **SC-003**: Every key press for marking, rating or navigating is visibly acknowledged in under
  50 ms.
- **SC-004**: A user can cull 500 items (mark each keep/reject) using only the keyboard, without
  ever needing the mouse.
- **SC-005**: In testing, 0 files are changed, moved or removed by any action other than a
  confirmed finalize.
- **SC-006**: The files removed by finalize match the files ticked in the overview exactly, in
  100% of test runs; unticked files are never removed.
- **SC-007**: 100% of marks and ratings survive closing and reopening the folder, including after
  a forced quit.
- **SC-008**: In usability testing, at least 90% of first-time users can open a folder, mark
  items, rate items and finalize without help.

## Assumptions

- Only the top level of the chosen folder is loaded; subfolders and multi-folder sessions are out
  of scope for this feature.
- Pairing is by matching base name within the same folder; HDR, panorama and bracket grouping is
  out of scope here and comes in a later feature.
- AI or algorithm-based suggestions (blur, eyes, duplicates) are out of scope for this feature.
- The embedded preview in RAW files, or the paired JPG, is good enough for thumbnails and the large
  view by default. Full RAW processing is used only for zoom and only when the user turns on the
  setting in FR-010d.
- Culling state is stored by the application (not in the image files); writing ratings to XMP
  sidecars for other tools is out of scope here.
- Organising kept files into an output folder structure is out of scope here and will be a
  separate feature.
- Shortcut customisation, colour labels and side-by-side compare are out of scope for this
  feature.
- The default keys follow common culling conventions so experienced photographers feel at home.
- The application runs on Windows, macOS and Linux with the same behaviour (constitution
  Principle VIII).
