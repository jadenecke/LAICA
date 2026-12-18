# Feature Specification: Duplicates and Folder Separation

**Feature Branch**: `015-duplicates-and-folders`

**Created**: 2026-12-18

**Status**: Draft

**Input**: User description: "add the possibility to disable the separation by folder (i.e. similar
to the sort by name/date); also add an automatic detection for duplicate images and with duplicate i
mean duplicate content. they may have different names or different file stats (like creation date
etc.), exif may be the same but one image also may be missing some exif data. so mostly whether the
pixel level data is identical. Maybe this can be done at the level of thumbnails first to identify
possible candidates and then tested on the full image?"

## Clarifications

### Session 2026-12-18

- Q: What happens with exact duplicates? → A: One copy stays; the others are suggested to remove
  under a new reason "Duplicate" ("same picture as …"); the user confirms or takes them back.
- Q: Which copy counts as the original? → A: The most complete one: a JPEG+RAW pair over a single
  file, then a real capture time and more camera information, then the earliest file name.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Turn folder separation off (Priority: P1)

A shoot was split by the camera into `100_FUJI` and `101_FUJI` in the middle of a series. The user
turns "Separate folders" off (View menu or key) for this folder: the gallery orders all photos by
time (or name) as if they were in one folder, the folder headings disappear, and groups may span
both folders. Turning it on again restores the folder sections. The choice is remembered per
folder, like the sort order.

**Why this priority**: Feature 012 made folders the strongest boundary; for camera-split folders
that is wrong and the user needs a way out without moving files.

**Independent Test**: A tree with one series split across two folders: separated → two groups and
two headings; not separated → one group, no headings, time order across folders; reopened → the
choice is kept.

**Acceptance Scenarios**:

1. **Given** a tree, **When** the user turns separation off, **Then** headings disappear, the order
   ignores folders, group suggestions may span folders, group names carry no folder label, and
   dragging photos between "folders" is allowed.
2. **Given** separation is off and a user group spans two folders, **When** separation is turned on
   again, **Then** that group is split by folder (each part keeps the name) and nothing else of the
   user's work changes.
3. **Given** separation was turned off for one folder, **When** another folder is opened, **Then**
   that folder uses its own setting (default: separated).

---

### User Story 2 - Exact duplicates are found (Priority: P1)

The user copied a card twice into the shoot, once renamed by an import tool that also dropped part
of the EXIF. LAICA finds every photo whose image content is identical to another one, keeps the most
complete copy as it is, and lists the other copies in "Suggested to remove" under "Duplicate —
same picture as DSCF1234". The user rejects them with one key (or takes them back).

**Why this priority**: Duplicates waste culling time and export space; the user asked for it.

**Independent Test**: A folder with an original, a renamed byte copy, a copy with EXIF removed, a
copy with a changed file date, and a visually similar but different photo: the three copies are
found, the original is not suggested, the similar photo is not a duplicate.

**Acceptance Scenarios**:

1. **Given** two files with identical pixels but different names, dates and EXIF, **When** the
   analysis has run, **Then** the less complete one is in "Suggested to remove" as "Duplicate"
   naming the other.
2. **Given** two photos of the same scene shot a second apart (similar, not identical), **Then**
   neither is a duplicate.
3. **Given** a JPEG+RAW pair and a JPEG-only copy of the same picture, **Then** the JPEG-only copy
   is the duplicate (the pair is more complete).
4. **Given** the user takes a duplicate back, **Then** it stays back for that file, like other
   suggestions.

### Edge Cases

- Only candidates are read in full: photos whose thumbnails are near-identical and whose image
  dimensions match (orientation ignored); everything else is never read for this.
- A copy with its orientation tag removed is the same picture (pixels are compared as stored).
- Re-encoded or resized copies are not exact duplicates (similar photos are feature 006's
  "Weaker near-duplicate").
- Duplicates across folders are found whether folders are separated or not.
- Three or more copies: one original, the others all point to it.
- An unreadable file: not a duplicate (never guessed).
- Suggestions switched off (level off) or the reason switched off: nothing is shown; hashes are
  still kept for later.
- Anonymous sessions: everything stays in the dataset.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The user MUST be able to switch folder separation on and off per folder (View menu,
  keyboard shortcut); default on; remembered with the folder like the sort order.
- **FR-002**: With separation off, the folder is treated as if all photos were in one folder:
  gallery order, group and stack suggestions, group names (no folder label), group edits, export
  numbering and content names ignore subfolders; no folder headings; folder navigation says so.
- **FR-003**: Turning separation on MUST split user groups that span folders into one group per
  folder (names kept) when the groups are suggested again.
- **FR-004**: LAICA MUST find photos whose stored image content is identical (pixel data of JPEGs,
  sensor data of RAW files), regardless of file names, file dates and EXIF/metadata.
- **FR-005**: Full files MUST only be read for candidates: near-identical thumbnails (perceptual
  hash) with matching image dimensions.
- **FR-006**: In each duplicate set the most complete copy (FR clarification) stays; the others
  appear in "Suggested to remove" under "Duplicate", naming the original; answers work as for other
  suggestions.
- **FR-007**: Content hashes MUST be stored per file signature (a changed file is hashed again) and
  never computed on the GUI thread.
- **FR-008**: The status bar's background work lists "Checking for duplicates" with progress.
- **FR-009**: The catalog stays readable by LAICA 0.1.0 (additive storage only).

### Key Entities

- **Folder separation**: per folder session, on/off.
- **Content hash**: per photo file kind (JPEG pixels, RAW sensor data), with the file signature.
- **Duplicate set**: photos with an equal content hash of the same kind; one original.

## Success Criteria *(mandatory)*

- **SC-001**: In the test set, 100 % of exact copies are found and 0 similar-but-different photos
  are reported.
- **SC-002**: For 1,000 photos without duplicates, finding candidates takes under 1 s and reads no
  photo file.
- **SC-003**: Switching folder separation re-arranges the gallery in under 1 s for 2,000 photos.

## Assumptions

- "Duplicate" means identical stored image data; for a RAW file the sensor data, for a JPEG the
  decoded pixels. Lossless rotations or re-encoding are not covered.
- Hashes are computed in the background analysis after the thumbnails' descriptors exist.
