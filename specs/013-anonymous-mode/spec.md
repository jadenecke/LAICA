# Feature Specification: Anonymous Mode

**Feature Branch**: `013-anonymous-mode`

**Created**: 2026-12-17

**Status**: Draft

**Input**: User description: "implement an anonymous mode where everything is fully seperated from
all the other datasets and nothing is stored within the general database. The mode should create a
new database which is just for the specific folder, and let the user decide where this dataset
lives. if this database file is deleted, there should be no trace left of the data. Also none of
the general database info should merge into the anonymous dataset."

## Overview

LAICA keeps everything it learns about a folder in its general catalog in the per-user data
folder: the photos and their decisions, groups, analysis, descriptions and the faces of the people
in them (the people database spans all folders and suggests names across folders), plus cached
thumbnails, the list of recent folders and the last export location. That is what makes moving
between shoots convenient, but some shoots must not leave anything behind: confidential work,
other people's photos, sensitive subjects.

Anonymous mode culls one folder with a **single dataset file** that the user places where they
want (for example on an encrypted or removable drive). Everything about that folder is kept only
in that file; nothing is written to the general catalog, the people database, the thumbnail cache
or any other LAICA location, and nothing from them is used for the folder. Deleting the file
removes every trace LAICA kept of the shoot.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Cull a folder anonymously (Priority: P1)

A photographer has a shoot of a client's private event. They choose File ▸ Open Folder
Anonymously…, pick the folder, and choose where the dataset file goes (their encrypted project
drive). They cull as usual: marks, ratings, groups, suggestions, comparison, Finish. The window
shows clearly that the session is anonymous. They close LAICA; nothing about the shoot is in
LAICA's own folders.

**Why this priority**: This is the feature: separation of one shoot from everything else.

**Independent Test**: Snapshot LAICA's data and cache folders, cull a folder anonymously (marks,
groups, analysis), close; the data and cache folders are byte-identical to the snapshot except for
files that contain no data about the shoot (see FR-006), and the dataset file holds the decisions.

**Acceptance Scenarios**:

1. **Given** LAICA is open, **When** the user chooses Open Folder Anonymously, picks a folder and
   a location for the dataset, **Then** the folder opens, the title bar and status bar say
   "Anonymous", and the dataset file exists at the chosen location.
2. **Given** an anonymous session, **When** the user marks, rates, groups and lets the analysis
   run, **Then** all of it is stored in the dataset file and none of it in the general catalog,
   the people database or the thumbnail cache.
3. **Given** an anonymous session, **When** the user closes the folder or quits, **Then** the
   folder is not in the recent folders, is not reopened at the next start, and the dataset file
   is a single file (no companion files next to it).

---

### User Story 2 - Nothing flows in from the general data (Priority: P1)

The folder was culled before in normal mode, and the user's person library knows the people in it.
In anonymous mode none of that appears: no earlier marks, no stored groups or analysis, no names
suggested from the library, no "restore your earlier decisions" offer. The anonymous dataset
starts empty and only holds what is done in it.

**Why this priority**: The user explicitly wants no general information merged into the
anonymous dataset; otherwise the dataset would carry data from outside the shoot.

**Independent Test**: Cull a folder normally (marks, named people), then open it anonymously:
nothing is marked, no person has a name, no restore is offered; the dataset file contains no row
that came from the general catalog or the people database.

**Acceptance Scenarios**:

1. **Given** a folder with decisions in the general catalog, **When** it is opened anonymously,
   **Then** all photos are unmarked and ungrouped and no restore banner appears.
2. **Given** the person library knows a person who appears in the folder, **When** faces are found
   in anonymous mode, **Then** no name is suggested from the library and named people in the
   anonymous dataset are never added to the library.
3. **Given** an anonymous session, **When** the user opens the same folder normally later,
   **Then** nothing from the anonymous session appears there.

---

### User Story 3 - Continue an anonymous dataset later (Priority: P2)

The next day the user chooses File ▸ Open Anonymous Dataset…, picks the dataset file, and continues
where they left off. If the photo folder has moved (another drive letter, a renamed folder), LAICA
asks for its new location.

**Why this priority**: Culling often spans several sittings; without it the mode is single-use.

**Independent Test**: Cull anonymously, close, reopen the dataset file: decisions, groups and
analysis are back; move the folder, reopen: LAICA asks for the folder and continues.

**Acceptance Scenarios**:

1. **Given** a dataset file from an earlier session, **When** the user opens it, **Then** its
   folder opens with all decisions, groups and analysis.
2. **Given** the folder was moved, **When** the dataset is opened, **Then** the user is asked to
   locate it; the photos are matched again within the dataset only.
3. **Given** a file that is not an anonymous dataset (or is damaged), **When** the user opens it,
   **Then** LAICA says so and opens nothing.

---

### User Story 4 - Delete the dataset, no trace left (Priority: P2)

When the shoot is done, the user deletes the dataset file (by hand or with "Delete this anonymous
dataset…" in LAICA). Nothing about the shoot remains in LAICA's data.

**Why this priority**: This is the promise of the mode; it must be verifiable.

**Independent Test**: After an anonymous session and deleting the file, search LAICA's data and
cache folders for the folder's path, the photos' names and their thumbnails: nothing is found.

**Acceptance Scenarios**:

1. **Given** an anonymous dataset that is not open, **When** the user deletes the file, **Then**
   LAICA's data and cache folders contain nothing about the shoot.
2. **Given** an open anonymous session, **When** the user chooses "Delete this anonymous
   dataset…" and confirms, **Then** the session closes and the file is removed (its pages
   overwritten before removal).

---

### User Story 5 - See and delete everything LAICA stored (Priority: P2)

Added 2026-12-18 at the user's request. In normal mode the user opens Settings ▸ Storage and sees
every file and folder LAICA created on the computer (catalog, people database, downloaded models,
thumbnail and model caches) with size and location. "Delete all LAICA data…" (also in the File
menu) warns what is lost, lists the files, and deletes them only after the user types
**confirm**; LAICA then closes and starts fresh next time.

**Why this priority**: The user wants to see what LAICA keeps and to be able to reset it
completely, the counterpart of anonymous mode for normal use.

**Independent Test**: With temporary LAICA folders, cull a folder, open Settings ▸ Storage (all
files listed), delete with a wrong word (nothing happens), then with "confirm": LAICA's files are
gone, other files in its folders and the photos are untouched.

**Acceptance Scenarios**:

1. **Given** LAICA has been used, **When** the user opens Settings ▸ Storage, **Then** every file
   or folder LAICA created is listed with its size and location; anything else in LAICA's folders
   is marked as not LAICA's.
2. **Given** the delete dialog, **When** the typed word is not "confirm", **Then** the delete
   button stays disabled and nothing is deleted.
3. **Given** "confirm" is typed and the user confirms, **Then** the listed files are deleted
   (databases overwritten first; downloaded models kept if the user ticks that), LAICA closes,
   and photos, anonymous datasets and files that are not LAICA's are untouched.

---

### Edge Cases

- The chosen dataset location is inside the photo folder (or a subfolder): refused — LAICA never
  writes into photo folders; the user picks another place.
- The chosen location is not writable or becomes unavailable during the session (drive removed):
  the session stops writing, the user is told, and nothing falls back to the general catalog.
- The dataset file already exists for another folder: the user is asked whether to replace it;
  it is never merged.
- LAICA crashes during an anonymous session: on the next start nothing anonymous is reopened. A
  crash in the middle of a write can leave the dataset's short-lived transaction file next to it;
  it holds only that dataset's data, is used and removed when the dataset is opened again, and
  goes away with the dataset when the user deletes both (the help text says so).
- Settings changed during an anonymous session: they are kept in the dataset file for this
  dataset and do not change the normal settings.
- Model downloads, the face-analysis consent, and the window size are not about the shoot: the
  face consent is asked again per anonymous dataset and stored in it; downloading models (which
  contain no shoot data) works as usual.
- Two LAICA windows: an anonymous session never shares caches with a normal session.
- Exported photos and photos moved to the Trash by Finish are the user's own actions on their
  files; the export log stays in the dataset file.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The user MUST be able to open a folder anonymously (menu and shortcut) and choose the
  location and name of its dataset file; the offered default name ("Anonymous dataset
  2026-12-17.laica") contains nothing about the folder.
- **FR-002**: An anonymous session MUST store everything about the folder (photos, decisions,
  groups, stacks, analysis, descriptions, faces and people, suggestions, export log, view state,
  settings changed during the session) only in its dataset file.
- **FR-003**: An anonymous session MUST NOT write anything to the general catalog, the people
  database, the thumbnail cache, the recent-folders list, the "reopen last folder" state, or any
  other file in LAICA's data and cache folders.
- **FR-004**: An anonymous session MUST NOT read or use any folder data of the general catalog or
  the people database (decisions, groups, analysis, faces, person library, moved-folder restore,
  name suggestions). It MAY read the user's settings (thumbnail size, keys, switches) as starting
  values without storing them in the dataset.
- **FR-005**: The dataset MUST be one file when LAICA is not writing to it: no companion files
  remain next to it after a transaction or after closing (a crash mid-write can leave the
  transaction file, which the next opening consumes).
- **FR-006**: Files in LAICA's data and cache folders that are not about any shoot (downloaded
  models, compiled model caches) MAY be written in anonymous mode; nothing else MAY change there.
- **FR-007**: Deleting the dataset file MUST leave no data about the shoot anywhere in LAICA's own
  data and cache folders; LAICA MUST offer to delete the open dataset, overwriting its content
  before removal.
- **FR-008**: The user MUST be able to reopen an anonymous dataset file and continue; a moved
  folder MUST be located by the user and matched within the dataset only.
- **FR-009**: The window MUST show at all times that the session is anonymous (title, status bar).
- **FR-010**: Thumbnails and previews in an anonymous session MUST be kept only in memory.
- **FR-011**: A dataset location inside the photo folder MUST be refused.
- **FR-012**: Every new action MUST have a keyboard shortcut (constitution VII).
- **FR-013**: Normal mode MUST behave exactly as before; nothing of an anonymous session appears in
  it.
- **FR-014**: Settings MUST list every file and folder LAICA created in its per-user folders, with
  size and location (US5).
- **FR-015**: "Delete all LAICA data" MUST delete only those files (never other files found in
  LAICA's folders, photos or anonymous datasets), only after a warning and the typed word
  "confirm"; LAICA closes afterwards.

### Key Entities

- **Anonymous dataset**: one file, chosen by the user, holding one folder's session (identity of
  the dataset, the folder's path, all data of FR-002); unrelated to the general catalog.
- **General catalog / people database**: unchanged; never read for the folder and never written
  during an anonymous session.
- **Session mode**: normal or anonymous; decides where data goes and which caches exist.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: After an anonymous session of 1,000 photos with full analysis, LAICA's data and cache
  folders differ from their state before only in files allowed by FR-006 (0 other changed files).
- **SC-002**: After deleting the dataset file, a search of LAICA's data and cache folders for the
  folder path, any photo file name and any thumbnail finds 0 matches.
- **SC-003**: An anonymous dataset opened for a folder with existing general data contains 0
  decisions, groups, faces or names that were not made in the anonymous session.
- **SC-004**: An anonymous session is as fast as a normal first opening of the folder (budget P1
  ≤ 3 s for the first thumbnails).
- **SC-005**: Reopening a dataset restores 100 % of its decisions and groups.

## Assumptions

- "No trace" covers LAICA's own storage. Traces the operating system keeps on its own (the Trash
  after Finish, file-system indexes, swap, the operating system's recent-items lists) are outside
  LAICA's control and are named in the help text; LAICA avoids adding the folder to lists it
  controls (recent folders, its own file-dialog history).
- The dataset file is not encrypted by LAICA; the user places it on storage protected as they
  need (an encrypted drive). Encryption can be a later feature.
- Thumbnails are not stored on disk in anonymous mode, so reopening a dataset decodes the
  thumbnails again (as a first opening does).
- The general settings are used as starting values (FR-004); a change during an anonymous session
  is stored only in the dataset.
- One anonymous session per window; normal folders open in normal mode as before.
