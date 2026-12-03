# Feature Specification: Face Recognition and Person Search

**Feature Branch**: `005-face-recognition`

**Created**: 2026-12-03

**Status**: Draft

**Input**: User description: "i want to add face recognition and the possibility to search the
dataset by specific persons. Also there should be an editable database of persons which is
universal to all local datasets, but the database must be local and it muste be easy to clear
everything or specific persons."

## Overview

Photographers often look for "every photo of the bride", "the shots with the client's CEO" or
"all pictures of my daughter" while culling. LAICA finds the faces in the photos on the user's own
computer, recognises people the user has named before — in any folder — and lets the user show
only the photos of one or more persons. The names and the face data form one personal *person
library* that lives only on this computer, that the user can edit at any time, and that can be
wiped completely or person by person in a few clicks.

Faces are biometric data. Everything in this feature stays local (constitution Principle I),
recognition only ever *suggests* who someone is (Principle II), and the user stays in control of
what is stored and for how long.

## Clarifications

### Session 2026-12-03

- Q: Should the person filter include suggested (unconfirmed) matches? → A: **Yes**: suggested and
  confirmed faces both count; suggested ones are marked as suggestions in the results.
- Q: Should face recognition be on by default? → A: **On by default** for every folder (it can be
  switched off in the settings).
- Q: Should LAICA ask before analysing faces for the first time? → A: **Yes, once**: before the
  first analysis a short explanation (what is stored, where, how to delete it) is shown and
  confirmed; declining switches face recognition off.
- Q: Where does the user name, merge and check the people of a folder? → A: In a **People section
  of the existing sidebar**: the folder's persons and unnamed face clusters with small sample faces
  and photo counts; the persons in the current photo are highlighted there.
- Q: Should named persons still be recognised after a folder's face data is cleared or its photos
  are deleted or exported? → A: **Yes**: each person keeps up to ~20 example faces in the library,
  independent of folders, removed only by deleting the person or clearing everything. Where the
  recognition method allows, these examples are kept **only as comparison data (a numeric
  description of the face), not as pictures**.
- Change request (after implementation): every face cluster of two or more faces is **added to
  the person library automatically** under a placeholder name ("Unnamed person N") and can be
  renamed later; the sidebar People list gets a right-click menu (filter, name / rename, merge,
  confirm, forget, library). See contracts/recognition-rules.md rule 2a.
- Change request (after implementation): a **"Sort people" board** (context S) shows every
  person, face group and single face of the folder as large tiles, look-alikes side by side, to
  merge many people quickly (shoots with 60–100 people); edits are undoable like the People
  list's. For calibration (T050) every named / confirmed face is **temporarily** stored as an
  example while recognition still uses `EXAMPLES_MAX` (20); this is switched off before release.
- Change request (after implementation): the board and the person library are **one People window**
  in the board's style ("This folder" / "All folders", V switches). The faces of the selected tile
  are sorted **most alike first** (faces that do not belong gather at the end), wrap into rows when
  the divider is dragged, open large in a window of their own (double-click / Space), and selected
  faces can be **moved to another person** (A) — the way to separate two persons merged by mistake.
- Q: Should the person search find photos across all folders or only in the open folder? → A:
  **The open folder**; in addition the person library lists each person's folders with photo
  counts and opens a chosen folder with that person's filter already on.
- Q: Should deleting a person or "Clear all people data" be undoable? → A: **No**: a confirmation
  states that it cannot be undone and lists what will be removed; the data is gone at once. All
  other people edits stay undoable.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Name the people in a shoot (Priority: P1)

The user opens a folder. LAICA finds the faces in the photos and gathers faces that look like the
same person into a few *face clusters* ("Unnamed person 1 · 34 photos"). The user names a cluster
("Anna"), merges two clusters that are the same person, or splits off faces that do not belong.
Named persons are stored in the person library.

**Why this priority**: Without named persons there is nothing to search for; naming a whole
cluster at once is what makes it fast.

**Independent Test**: Open a folder with photos of three people; give each cluster a name; check
that the library lists the three persons with their photo counts and a face thumbnail each.

**Acceptance Scenarios**:

1. **Given** a folder with photos of people, **When** it is opened, **Then** the faces are found
   in the background without slowing the gallery, and the People section of the sidebar lists the folder's named persons and face clusters with
   a sample face and the number of photos.
2. **Given** a face cluster, **When** the user gives it a name, **Then** a person of that name is
   created in the person library (or, if the name already exists, the faces are added to that
   person) and the cluster shows the name.
3. **Given** two clusters of the same person, **When** the user merges them, **Then** they become
   one; **Given** a face in the wrong cluster, **When** the user removes it or moves it to another
   person, **Then** the change is kept and used for future recognition.
4. **Given** a face that is not of interest (a passer-by, a poster), **When** the user marks it
   "ignore", **Then** it is not suggested again.
5. **Given** any naming, merging or moving, **When** the user presses undo, **Then** it is undone.

---

### User Story 2 - Find the photos of a person (Priority: P1)

The user chooses one or more persons and the gallery shows only the photos they appear in. Persons
can be combined ("Anna and Ben together" or "Anna or Ben").

**Why this priority**: This is the search the user asked for; it is the reason to name persons.

**Independent Test**: In a folder with named persons, filter by one person, by two persons
together and by either of two persons; check the photos shown against a hand-made list.

**Acceptance Scenarios**:

1. **Given** named persons in the folder, **When** the user picks a person (by key, from the
   People section of the sidebar, or by typing part of the name), **Then** only photos with that person are shown,
   and the filter is shown like the other filters (feature 003) and cleared by Escape.
2. **Given** two persons, **When** the user combines them, **Then** "together" shows photos with
   both, "either" shows photos with at least one.
3. **Given** a person filter, **When** the user also filters by mark, rating or type (features
   001–004), **Then** the filters combine.
4. **Given** a stack (feature 004) or a group (feature 003), **When** a person appears in one of
   its frames, **Then** the stack or group is shown by the filter.

---

### User Story 3 - Recognise known persons in new folders (Priority: P2)

When the user opens another folder, LAICA recognises the persons already in the library and
suggests their names on the matching faces; the user confirms or rejects the suggestions,
individually or all at once per person.

**Why this priority**: The library being universal across folders is what makes naming worth the
effort — but search already works per folder without it.

**Independent Test**: Name two persons in folder A; open folder B with photos of the same people
and a stranger; check that the two are suggested by name, the stranger is not, and that confirming
or rejecting works.

**Acceptance Scenarios**:

1. **Given** persons named in an earlier folder, **When** a new folder is analysed, **Then**
   faces that match a known person are suggested with that person's name, visibly marked as a
   suggestion, and unknown faces form unnamed clusters as in US1.
2. **Given** suggested matches, **When** the user confirms one, a whole person's suggestions at
   once, or rejects one, **Then** confirmed faces count as that person, rejected faces are not
   suggested for that person again, and each action is undoable.
3. **Given** an uncertain match, **When** the evidence is weak, **Then** no name is suggested
   (LAICA prefers an unnamed face to a wrong name).
4. **Given** the person filter (US2), **When** suggested matches are not yet confirmed, **Then**
   the photos with suggested matches are shown too, and those photos carry a "suggested" mark so
   the user can tell them from confirmed ones.

---

### User Story 4 - Edit and clear the person library (Priority: P2)

The user opens the person library (shared by all folders): renames persons, merges duplicates,
sees for each person how many faces they have and in which folders (opening one with the person's
filter on), deletes single persons,
or clears the whole library — and also clears what LAICA found in one folder.

**Why this priority**: The user explicitly wants easy, complete removal of biometric data; it is
also needed before trusting the feature at all.

**Independent Test**: Delete one person and check that no face data of that person remains and
that their faces are not recognised any more; clear the whole library and check that nothing is
left and folders show no names.

**Acceptance Scenarios**:

1. **Given** the person library, **When** the user renames or merges persons, **Then** the change
   is shown in every folder.
2. **Given** a person, **When** the user deletes them (after a confirmation that says what is
   removed and that this cannot be undone), **Then** the person, their face data and their face thumbnails are removed from this
   computer, and their faces are no longer recognised; the photos themselves are never touched.
3. **Given** the library, **When** the user chooses "Clear all people data" and confirms, **Then**
   all persons, all face data and all face thumbnails of all folders are removed at once, and the
   result is reported ("12 persons and 3,480 faces removed").
4. **Given** a person in the library, **When** the user opens one of the folders listed for them,
   **Then** that folder opens with the person's filter already on.
5. **Given** an opened folder, **When** the user clears its face data, **Then** the faces found in
   that folder are removed; named persons stay in the library but lose the faces from that folder.
6. **Given** face recognition switched off in the settings, **Then** no faces are analysed in any
   folder until it is switched on again.
7. **Given** LAICA has never analysed faces on this computer, **When** a folder is opened for the
   first time with face recognition on, **Then** a short explanation is shown once and the
   analysis starts only after the user confirms; declining switches face recognition off.

---

### User Story 5 - See who is in a photo (Priority: P3)

In the large view and the sidebar, the user sees the persons in the current photo (names, or
"unnamed"), can show face frames on the photo, and can name or correct a single face there.

**Why this priority**: Helpful for checking and correcting, but search and naming work without it.

**Independent Test**: Open the large view on a photo with two named persons and one stranger;
check names, face frames and correcting one face.

**Acceptance Scenarios**:

1. **Given** a photo with faces, **When** it is selected, **Then** the sidebar lists the persons in
   it (named, suggested, unnamed).
2. **Given** the large view, **When** the user switches face frames on, **Then** each face is
   framed with its name or "?"; selecting a frame lets the user name, correct or ignore the face.

---

### Edge Cases

- **No faces**: a folder of landscapes shows "No faces found" and no clusters; nothing is stored.
- **Very small, blurred, turned-away or partly hidden faces**: may not be found, or only found
  without a confident match; they are never forced into a person.
- **Crowds** (many faces per photo): every face is found up to a sensible size limit; analysis
  time grows but the gallery stays responsive.
- **Twins, children growing up, glasses / masks**: matches may be uncertain; the user can add
  faces to a person to improve recognition, and rejecting a wrong match is remembered.
- **JPG+RAW pairs and stacks**: a pair is analysed once; stacks (feature 004) are analysed per
  frame but a person counts once per stack for counts and filters.
- **Moved or renamed folders**: faces of a folder follow it like culling decisions do (feature 001
  restore); after a move the faces are matched again rather than lost.
- **Photos removed by Finalize or moved by Export**: their faces disappear from the folder's
  results; the person keeps their example faces and is still recognised elsewhere.
- **The same person under two names** in different folders: the user merges them in the library.
- **Deleting a person who is also named elsewhere**: all of their faces in all folders lose the
  name; the confirmation states the number of folders and faces affected.
- **Recognition switched off or the analysis interrupted**: the folder can be culled normally;
  analysis resumes where it stopped.

## Requirements *(mandatory)*

### Functional Requirements

**Finding and grouping faces (US1)**

- **FR-001**: The system MUST find faces in the photos of an opened folder, on the user's computer
  only, in the background after the folder's thumbnails and metadata (perf, feature 001).
- **FR-002**: The system MUST group faces that look alike into clusters within a folder and
  propose them as "unnamed person" with the number of photos and a sample face, listed in a People
  section of the sidebar together with the folder's named persons (clarified); the section works by
  keyboard and mouse, and highlights the persons in the current photo.
- **FR-003**: The user MUST be able to name a cluster (new person or existing person), merge
  clusters, move faces between persons or clusters, remove a face from a person and mark faces
  as "ignore"; every such change MUST be undoable and kept.
- **FR-004**: Face analysis MUST never change marks, ratings, groups or files (Principle II) and
  MUST never write into the photo folders.

**Search (US2)**

- **FR-005**: The user MUST be able to filter the gallery and the large view of the open folder
  (searching across folders is out of scope) by one person, by
  several persons together (all of them in the photo) or by several persons as alternatives (any
  of them), by keyboard, from the People section of the sidebar and by typing part of a name.
- **FR-006**: The person filter MUST combine with the existing mark, rating and type filters and
  MUST be cleared like them (Escape, chips).
- **FR-007**: A stack or group MUST be shown by the person filter when the person appears in any
  of its photos.
- **FR-008**: Unnamed clusters MUST be searchable too ("Unnamed person 3"), so the user can find
  someone before naming them.

**Recognition across folders (US3)**

- **FR-009**: The system MUST compare the faces of a newly analysed folder with the persons in the
  person library and suggest a name only when the match is confident; suggestions MUST be visibly
  distinct from names the user gave or confirmed and MUST state that they are suggestions.
- **FR-010**: The user MUST be able to confirm or reject a suggestion singly or all suggestions
  for one person at once; rejected suggestions MUST NOT be repeated for that face and person.
- **FR-011**: Confirmed and user-named faces MUST be used to recognise the person better in later
  folders.
- **FR-012**: The person filter MUST include faces suggested as the person as well as named and
  confirmed ones; results that rest only on a suggestion MUST be marked as such.

**Person library and clearing (US4)**

- **FR-013**: There MUST be exactly one person library per user on this computer, shared by all
  folders, stored only locally in LAICA's own per-user data, never inside photo folders and never
  sent anywhere (Principle I).
- **FR-014**: The library MUST let the user view all persons (name, sample face, number of faces,
  the folders they appear in with photo counts), rename, merge and delete persons, and open one of
  those folders with the person's filter already on. The sample face is cut on the fly from
  a photo that is still available; if none is, a placeholder is shown.
- **FR-014a**: Each person MUST keep up to about 20 example faces (chosen from the faces the user
  named or confirmed, varied in pose and age of the photo) in the library, independent of folders,
  so recognition keeps working after folders are cleared, culled or exported. Where the recognition
  method allows, an example face MUST be stored only as comparison data, not as a picture of the
  face; if a picture is unavoidable, it MUST be small and is removed with the person.
- **FR-015**: Deleting a person MUST remove the person, their example faces, all face data that
  identifies them and all their face thumbnails from this computer, after a confirmation stating
  what will be removed and that it cannot be undone (clarified: not undoable);
  their faces in folders become unnamed and are not matched to them again.
- **FR-016**: "Clear all people data" MUST remove all persons, all faces of all folders and all
  face thumbnails in one confirmed, not undoable step and report what was removed; afterwards no face data is
  left on the computer.
- **FR-017**: The user MUST be able to clear the face data of the opened folder only; persons and
  their example faces in the library are kept.
- **FR-018**: Face recognition MUST be on by default for every folder and switchable off in the
  settings; when off, no faces are analysed or stored.
- **FR-018a**: Before the first face analysis on this computer, LAICA MUST show once a short
  explanation — that faces are analysed and stored only on this computer, what is stored, and how
  to delete it — and ask for confirmation. Confirming enables the analysis; declining switches
  face recognition off (it can be switched on later in the settings, which shows the explanation
  again). Nothing is analysed before the answer.
- **FR-019**: Removed face data MUST NOT remain in caches or backups LAICA keeps; deleted means
  gone from LAICA's storage (the photos themselves are never touched by this feature).

**Seeing faces (US5)**

- **FR-020**: The sidebar's People section MUST show which persons are in the current photo
  (named, suggested, unnamed);
  the large view MUST be able to show face frames with names and let the user name, correct or
  ignore a face there.

**General**

- **FR-021**: Every new action MUST have a keyboard shortcut in the registry, appear in the
  shortcut reference, the Quick Start and the key hints where relevant (Principle VII).
- **FR-022**: Face finding and recognition MUST run on the CPU within the budgets below and use a
  GPU when one is available (Principle V); the models MUST ship with LAICA (no download needed,
  Principle I).

### Key Entities

- **Face**: one face found in one photo: where it is in the photo, a small face thumbnail, the
  data used to compare faces, its state (unnamed, suggested as a person, named / confirmed by the
  user, ignored), the folder and photo it belongs to.
- **Face cluster**: faces of one folder that look alike and have no name yet ("Unnamed person n").
- **Person**: a name given by the user and up to ~20 example faces (comparison data, kept
  independent of folders) that define them; shared by all folders (the person library). The
  faces in folders that are named or confirmed as this person link to it.
- **Rejection**: "this face is not this person" — remembered so the suggestion is not repeated.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Naming the people of a shoot with 5 persons takes the user at most one action per
  person in the common case (one cluster per person), plus corrections.
- **SC-002**: On a reference set of shoots, at least 90 % of the faces of named persons that are
  frontal and at least 80 pixels tall are found and suggested with the right name in a new folder;
  at most 2 % of suggestions name the wrong person.
- **SC-003**: Filtering a folder of 1,000 photos by a person shows the result in under 1 second
  after the faces are analysed.
- **SC-004**: Opening a folder is not measurably slower than before (within the feature 001
  budgets); face analysis of 1,000 photos finishes within 10 minutes on a CPU-only reference
  machine, without the gallery stalling.
- **SC-005**: After "Clear all people data" or deleting a person, no name, face thumbnail or face
  comparison data of the removed persons can be found in LAICA's storage (100 %, verified by test).
- **SC-006**: 100 % of naming, merging, moving and confirming actions survive closing and
  reopening LAICA, and each can be undone in the session.

## Assumptions

- The person library is per user account on this computer; there is no sharing, syncing, import
  or export of persons in this feature.
- Search works within the open folder; the library leads to the other folders a person appears
  in. A search across all folders in one result view of photos from many folders is out of scope
  (clarified).
- Face finding and comparison use models that ship with LAICA and run offline; their licences
  allow use in LAICA (to be checked in planning).
- Recognising people by their clothes, body shape or context, and age or emotion estimation, are
  out of scope; only faces are used.
- The feature is for the photographer's own culling; legal duties for processing other people's
  biometric data (e.g. consent of the people photographed) rest with the user — LAICA supports
  them by keeping everything local, explaining it once before the first analysis, and making it
  switchable off and easy to delete.
- A face counts for search when it is named, confirmed or suggested (clarified); ignored and
  rejected faces never count.
- Existing behaviour stays: groups, stacks, comparison, export and Finalize keep working; person
  filters add to the existing filters.
