# Feature Specification: Subfolders

**Feature Branch**: `012-subfolders`

**Created**: 2026-12-17

**Status**: Draft

**Input**: User description: "scan the input directory recursively so all sub-directories are also
listed. the folder structure should be reflected in the grouping more distinctly than the day
separation."

## Overview

LAICA opens one folder and shows only the photos directly in it. Many shoots are stored as a
folder with subfolders: one per card, per location, per part of an event, or as the camera's own
`DCIM/100…` folders. Today the user has to open each subfolder on its own, so a shoot cannot be
culled, grouped or finished in one pass.

This feature opens a folder with everything below it. Each photo stays where it is on disk. The
gallery shows the folder structure as its top level: a folder is a clearly marked section,
stronger than the day separation, and the days and groups of a folder sit inside it. Group
suggestions never mix photos of two folders, and a group's suggested name says which folder it
comes from. Everything else (decisions, stacks, people, suggestions, descriptions, Finish) works
across the whole tree as it does for one folder; the export is flat, as if all photos came from one
folder, with the folder carried in the group names.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Open a shoot with subfolders (Priority: P1)

A photographer copies two cards into `Wedding/CardA` and `Wedding/CardB` and opens `Wedding`. The
gallery shows the photos of both cards, the photos directly in `Wedding` (if any) first, then
`CardA`, then `CardB`, each under a heading with the folder's name. Keep, reject, rate, the
large view and all suggestions work on every photo.

**Why this priority**: Without it nothing else of this feature exists; it removes the need to open
every subfolder separately.

**Independent Test**: Open a folder with photos in two subfolders and one level deeper; every
photo is listed once, under its folder's heading, and decisions on them survive closing and
reopening.

**Acceptance Scenarios**:

1. **Given** a folder with photos in `A/`, `B/` and `B/C/`, **When** the user opens it, **Then**
   all photos appear, in the order: the folder's own photos, `A`, `B`, `B/C`, each section under
   a heading naming its folder path.
2. **Given** `IMG_1.JPG` in `A/` and `IMG_1.JPG` in `B/`, **When** the folder is opened, **Then**
   they are two separate photos (same name, different folders), and `A/IMG_1.JPG` pairs only with
   a RAW file in `A/`.
3. **Given** the user marked photos in a subfolder, **When** they close and reopen the parent
   folder, **Then** the marks are still there.
4. **Given** a hidden folder (name starting with ".") or a system folder (e.g. a recycle bin)
   inside the shoot, **When** the folder is opened, **Then** its files are not listed.

---

### User Story 2 - Folders are the strongest separation (Priority: P1)

Within each folder the gallery separates days and groups as before. A group never contains photos
of two folders, even when they were taken a second apart (two cameras, two cards). The folder
heading is visibly stronger than a day's mark, in the gallery with bands and in the group
gallery.

**Why this priority**: This is how the user organised the shoot; mixing folders in one group would
undo that organisation and be a correction in every shoot.

**Independent Test**: Two subfolders with photos of the same minute: the suggestion puts them into
different groups; each folder has its own heading above its first day.

**Acceptance Scenarios**:

1. **Given** photos in `A/` and `B/` taken within the same minute of the same scene, **When**
   groups are suggested, **Then** no group contains photos of both folders.
2. **Given** a folder whose photos span two days, **When** the gallery is shown, **Then** the
   folder heading comes first and the two day marks follow inside it.
3. **Given** the user drags photos of `A/` onto a group of `B/`, **When** they drop them, **Then**
   nothing changes and the user is told that groups stay within their folder.
4. **Given** the group gallery, **When** the user steps through groups, **Then** each folder
   begins with its heading, and the groups of that folder follow.

---

### User Story 3 - Move between folders (Priority: P2)

The user jumps to the next or previous folder with one key, as they can jump between groups and
stacks. The status bar's folder box shows how many photos each subfolder holds.

**Why this priority**: Large trees are only practical when the user can move by folder; without it
everything still works, only slower.

**Independent Test**: In a tree of three subfolders, the next-folder key moves the selection to
the first photo of each folder in turn.

**Acceptance Scenarios**:

1. **Given** the selection is in `A/`, **When** the user presses the next-folder key, **Then** the
   first photo of `B/` is selected and scrolled into view.
2. **Given** the large view shows a photo of `B/`, **When** the user presses previous-folder,
   **Then** it shows the first photo of `A/`.

---

### User Story 4 - Group names carry the folder; Finish exports flat (Priority: P2)

A group's suggested name starts with its folder's name ("Card10 · 2026-05-17 14-30 Series 1",
shown as "Card10 · 14-30 Series 1" under the day mark; content names likewise: "Card10 · cake on a
table"), so the name alone tells where the group comes from. When the
user finishes the shoot, the kept photos are exported exactly as if they all came from one folder:
one export folder with a folder per group and one `Singles` folder, no copy of the subfolder
structure. Because the folder is part of the group names, groups of different folders get
different export folders. Rejected photos go to the Trash from wherever they are; the overview
shows each file's folder.

**Why this priority**: The export must stay as simple to browse as today; the group names keep
the information which folder a series came from. Finish is the last step of every shoot.

**Independent Test**: Keep photos in two groups of `A/` and one of `B/C/`, plus singles in both,
export: the export folder holds three group folders named with `A` / `C` and one `Singles` folder
with the singles of both folders, and no `A/` or `B/` folders; rejected files of both folders are
in the Trash after confirmation.

**Acceptance Scenarios**:

1. **Given** kept photos in groups of the folder itself and of `A/`, **When** the user exports,
   **Then** all group folders are directly in the export folder; the folder's own groups are named
   as before and `A`'s groups start with "A · ".
2. **Given** kept singles `A/IMG_1.JPG` and `B/IMG_1.JPG`, **When** the user exports, **Then** both
   are in `Singles`, the second with the usual " (2)" suffix.
3. **Given** the user renamed a group of `A/` to "First dance", **When** it is shown or exported,
   **Then** it is called "First dance" (the user's name is never changed).
4. **Given** rejected photos in `B/C/`, **When** the user confirms the removal, **Then** they are
   moved to the Trash and the overview listed them with `B/C/`.

---

### User Story 5 - Choose: with or without subfolders (Priority: P3)

A setting turns subfolders off, so a folder opens with only its own photos as before. Turning it
off and on again loses no decisions on the photos in subfolders.

**Why this priority**: Some folders contain unrelated subfolders (exports of other tools, old
selections); the user needs a way back to the previous behaviour.

**Independent Test**: Mark a photo in a subfolder, turn the setting off (the photo is no longer
listed, nothing is reported missing), turn it on: the mark is back.

**Acceptance Scenarios**:

1. **Given** the setting is off, **When** a folder with subfolders is opened, **Then** only its own
   photos are listed and no subfolder photo is reported missing.
2. **Given** a subfolder photo was marked and the setting is turned off and on, **When** the
   folder is open again, **Then** the mark is unchanged.

---

### Edge Cases

- A subfolder is added, removed or renamed while the folder is open: the photos appear, are shown
  as missing, or (after a rename) are found again by the moved-photo recognition, as for single
  files today.
- A symbolic link to a folder: not followed (avoids loops and photos listed twice).
- An unreadable subfolder (permissions): skipped; the rest of the tree opens, and the folder box
  names the unreadable folder.
- A very large tree (e.g. a whole photo library opened by mistake, more than 20,000 photos): the
  user is told how many photos were found and can continue or open only the top level.
- An empty subfolder or one with only sidecars: no heading.
- Photos in the root and in subfolders with identical capture times: never one group, never one
  stack.
- A folder opened earlier on its own and now as part of its parent: the parent has its own
  catalog; the decisions made in the subfolder's own session are offered as before by the
  moved-folder restore only when the parent has no decisions yet (unchanged rule).
- The export folder can still not be the shoot folder or inside it (anywhere in the tree).
- Two kept photos with the same file name from different folders in one export folder (`Singles`,
  or a user group renamed to the same name): the second gets the existing " (2)" suffix.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Opening a folder MUST list the supported photos in the folder and in all its
  subfolders, at any depth, when the subfolder setting is on (default).
- **FR-002**: Hidden folders (name starting with "."), symbolic links to folders and known system
  folders (recycle bins, thumbnail caches of NAS systems, `System Volume Information`) MUST NOT be
  scanned.
- **FR-003**: JPEG, RAW and sidecar files MUST pair only with files in the same folder; a photo is
  identified by its folder and base name.
- **FR-004**: The gallery MUST order photos by folder first (the folder's own photos, then
  subfolders in natural name order, depth first), then by the chosen order within each folder.
- **FR-005**: Each folder that contains photos MUST be introduced by a heading with its path
  relative to the opened folder; the heading MUST be visually stronger than a day's mark, in the
  gallery (with and without bands) and in the group gallery. The opened folder's own photos have
  no heading when it has no subfolders with photos (so a flat folder looks exactly as before).
- **FR-006**: Suggested groups and suggested stacks MUST NOT contain photos of two folders.
  Within a folder, grouping works exactly as before (days, time, look, subjects, content).
- **FR-007**: User actions that would put photos of two folders into one group or one stack
  (drag and drop, move to group, merge, new stack) MUST be refused with a short message; nothing
  changes.
- **FR-008**: The user MUST be able to jump to the next and previous folder with a keyboard
  shortcut, in the gallery, the group gallery and the large view.
- **FR-009**: Decisions, ratings, groups, stacks, people, suggestions and descriptions of photos in
  subfolders MUST be stored and restored like those of the folder's own photos.
- **FR-010**: The export MUST NOT recreate the folder structure: kept photos of all folders are
  exported as if they came from one folder (group folders and one `Singles` folder directly in the
  export folder), with the existing naming and clash rules.
- **FR-010a**: When the opened folder has subfolders with photos, the suggested name and the
  content name of a group in a subfolder MUST start with that subfolder's name followed by " · "
  (the last part of its path; the full path when two subfolders share that name). Groups of the
  folder's own photos and names given by the user are unchanged. Export folder names derive from
  these names.
- **FR-011**: The removal (Trash) MUST handle files in subfolders; its overview MUST show each
  file's folder. Only `core/finalize.py` and `core/export.py` move or remove files (unchanged).
- **FR-012**: Changes anywhere in the tree (files or subfolders added, removed, renamed) MUST be
  picked up while the folder is open, as for the folder itself today.
- **FR-013**: A setting "Include subfolders" (default on) MUST switch the scan between the whole
  tree and the top level only; photos in subfolders are then neither listed nor reported missing,
  and their stored decisions are kept.
- **FR-014**: When a scan finds more than 20,000 photos, the user MUST be asked whether to open
  them all or only the folder's own photos, before anything else is analysed.
- **FR-015**: A flat folder (no subfolders with photos) MUST look and behave exactly as before,
  and its existing catalog MUST stay valid without migration of its photos.
- **FR-016**: The status bar's folder box MUST list the subfolders with their number of photos.

### Key Entities

- **Photo (item)**: now identified by its path relative to the opened folder (folder part + base
  name); the folder part is empty for the folder's own photos.
- **Subfolder**: a folder below the opened one that contains photos; has a relative path, a
  display name and a position in the folder order; holds days, groups and stacks.
- **Scan scope**: whole tree or top level only (the setting), plus the rules for skipped folders.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A shoot of 2,000 photos in 10 subfolders shows its first thumbnails as fast as a
  flat folder of the same size (within 10 %; budget P1 ≤ 3 s).
- **SC-002**: No suggested group or stack contains photos of two folders (0 in all tests and on
  the test shoots).
- **SC-003**: A folder without subfolders gives the same gallery order, groups, names and export
  as before the feature (regression suite unchanged).
- **SC-004**: Turning "Include subfolders" off and on keeps 100 % of the decisions in subfolders.
- **SC-005**: The user reaches the first photo of any folder with at most one key press per
  folder.
- **SC-006**: In an export of a tree, no two groups of different folders share an export folder,
  and the export holds no folder copied from the tree.

## Assumptions

- Subfolder scanning is on by default; the user asked for it, and a flat folder is unaffected.
- The folder boundary is stronger than a day: a shoot split by the camera into `100…`/`101…`
  folders is split into separate groups at the folder change. The user can turn subfolders off or
  reorganise the folders; joining groups across folders is not offered (FR-007).
- Folder order is the natural name order (`Card2` before `Card10`), the folder's own photos first;
  there is no manual folder order.
- One catalog per opened folder, as today; photos are identified by relative path, so the
  folder's own photos keep their identity in existing catalogs.
- The export is flat (user decision): the subfolders show only in the group names. The number
  prefix (feature 009) runs once through the whole export in gallery order (folder order, then
  capture order).
- The folder part of a name is the subfolder's last path part ("Detail" for `Card10/Detail`), the
  whole path joined with " › " only when two subfolders share a last part; " · " separates it from
  the time or content part.
- People, the person library and searches span the whole tree; a search shows matches in match
  order without folder headings (as it shows them without group bands today).
