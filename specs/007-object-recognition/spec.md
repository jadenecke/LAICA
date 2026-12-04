# Feature Specification: Subjects and Objects

**Feature Branch**: `007-object-recognition`

**Created**: 2026-12-04

**Status**: Draft

**Input**: User description: "object recognition via two models, one for the main subject, i.e. "What is
this photo about, and where?" Works for any subject, including a flower, a building or a cup. Gives
"Subject out of focus" its subject." and second Named objects "There's a dog, two people and a
bicycle here." Frames with labels, search and filter by object.", Only later to implement a
image-to-text embedding model (lets see if necessary). The object recognition should serve mostly
two purposes, first for filtering whether a given subject is in/out of focus and second, for the
grouping of the images into the groups."

## Clarifications

### Session 2026-12-04

- Q: How strongly should a change of subject split a series? → A: It weighs in with time and look;
  within a few seconds a subject change splits only if the photos also look somewhat different, with
  larger gaps it splits on its own.

## Overview

LAICA learns to see what a photo is about. For every photo it finds, on the user's own computer:

1. **The main subject** — the part of the photo the picture is about, whatever it is: a person, a
   flower, a building, a cup, a dog. Where it is in the frame, as an outline.
2. **Named objects** — everyday things it can name, each with a frame and a label: "dog",
   "2 × person", "bicycle", "car", "bird", "cup".

These serve two main purposes:

- **Focus on what matters**: "Subject out of focus" (feature 006) no longer depends on faces only.
  When the main subject — a flower, an animal, a building detail — is soft while something else is
  sharp, LAICA can suggest the photo; and a sharp subject keeps a photo out of "Blurred" or
  "Subject out of focus".
- **Better photo groups** (feature 003): photos showing the same subject belong together more
  likely; a change of subject within a series is a hint that a new group starts.

In addition the user can **see** subjects and objects (frames with labels in the large view, like
face frames) and **find and filter** photos by object ("show the photos with a dog").

Free-text search ("sunset at the beach") with a much larger image-and-text model is explicitly
**not** part of this feature; it may come later if needed.

Constitution: everything runs locally (Principle I); recognition only informs suggestions and
views, it never decides (Principle II); it works in the background without slowing culling
(Principle IV) on the CPU (Principle V); stacks are judged as a whole (Principle VI).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Subject out of focus for any subject (Priority: P1)

A photographer shoots flowers, a dog and architecture details. In several frames the autofocus
landed on the background. LAICA finds the main subject of each photo, notices that the subject is
soft while the background is sharp, and lists those frames under "Subject out of focus" — no faces
needed. Frames where the flower is sharp are not suggested, even if most of the photo is soft
(shallow depth of field on purpose).

**Why this priority**: The user's first purpose; it completes "Subject out of focus" (feature 006,
follow-up T059), which today only works with faces.

**Independent Test**: Use test photos of a non-person subject (sharp subject / soft background and
soft subject / sharp background); check only the second is suggested, with the subject outlined in
"Show why".

**Acceptance Scenarios**:

1. **Given** a photo whose main subject (no face) is soft while another part is clearly sharp,
   **When** the analysis has finished, **Then** it is suggested as "Subject out of focus" and
   "Show why" outlines the subject and states its focus.
2. **Given** a photo with a sharp main subject on a soft background, **When** it is analysed,
   **Then** it is not suggested for "Subject out of focus" nor "Blurred".
3. **Given** a photo with a face, **When** the subject is chosen, **Then** faces keep priority as in
   feature 006 (a sharp face keeps the photo; soft faces with a sharp background are suggested).
4. **Given** a photo without a clear main subject (a wide landscape, an even texture), **When** it
   is analysed, **Then** "Subject out of focus" is not suggested; "Blurred" still applies when
   nothing is sharp.
5. **Given** the user's earlier "not a reject" answers, **When** subjects are found later, **Then**
   dismissed photos are not suggested again for the same reason (feature 006 rules).

---

### User Story 2 - Groups that follow the subject (Priority: P1)

At an event the photographer alternates within a minute between the speaker, the audience and a
detail of the stage. Today such photos can end up in one group because they were shot close
together. With subjects and objects known, LAICA's group suggestions follow the subject: the
series of the speaker, the series of the audience and the detail become separate groups; ten
frames of the same dog in different poses stay one group even though they look less alike.

**Why this priority**: The user's second purpose; better groups speed up "pick the best of each
group".

**Independent Test**: Use a test shoot whose series are known (labelled); compare the group
suggestions with and without subjects; groups the user edited are never changed.

**Acceptance Scenarios**:

1. **Given** neighbouring photos whose main subjects clearly differ (e.g. person vs. building
   detail), **When** groups are suggested, **Then** a new group starts between them if they were
   taken more than a few seconds apart, or, within a few seconds, if the photos also look somewhat
   different; a burst where the subject briefly leaves the frame stays together.
2. **Given** photos of the same subject that look less alike (different angles, poses), **When**
   groups are suggested, **Then** they are more likely to stay in one group than without subjects.
3. **Given** groups the user created, renamed, merged or split, **When** subjects become known,
   **Then** those groups are not changed (feature 003: the user's groups are kept).
4. **Given** subjects are still being analysed, **When** the gallery shows groups, **Then** the
   groups are refined as results arrive without disturbing the user's place in the gallery.

---

### User Story 3 - See subjects and objects (Priority: P2)

In the large view the photographer switches on the frames (the same key as face frames): the main
subject is outlined, named objects carry a small label ("dog", "bicycle"), faces keep their names.
The sidebar shows what is in the current photo ("Main subject: dog · Objects: dog, 2 × person,
bicycle").

**Why this priority**: Makes the recognition visible and checkable; it explains focus
suggestions and group decisions.

**Independent Test**: Open a photo with known objects; switch frames on; check outline, labels and
the sidebar list.

**Acceptance Scenarios**:

1. **Given** frames are on, **When** a photo is shown, **Then** the main subject is outlined and
   each named object has a frame with its name; frames stay aligned when zooming and panning.
2. **Given** a photo is selected, **When** the sidebar is shown, **Then** it lists the main subject
   (as a name when it matches a named object, otherwise "Main subject") and the named objects with
   counts.
3. **Given** a photo with nothing recognised, **When** frames are on, **Then** a short note says
   so; nothing is drawn.

---

### User Story 4 - Find and filter by object (Priority: P2)

The photographer wants all photos with the dog. They type "dog" in the find field (the same as for
persons) and the gallery shows only those photos; with a second object ("dog" together with
"person") it narrows further, as with persons.

**Why this priority**: Useful, but secondary to focus and grouping (user's purposes).

**Independent Test**: In a folder with known objects, filter by one object, then by two (together
/ either); check exactly the right photos are shown.

**Acceptance Scenarios**:

1. **Given** objects are known, **When** the user types part of an object's name in the find
   field, **Then** matching objects are offered with their photo counts and choosing one filters
   the gallery.
2. **Given** a filter by object, **When** a second object or a person is added "together" or
   "either", **Then** the filter combines them like the person filter (feature 005).
3. **Given** a closed stack, **When** any of its frames contains the object, **Then** the stack is
   shown once.

---

### Edge Cases

- **Several candidates for the main subject** (two people, a person with a dog): the most prominent
  region is the main subject; faces keep priority for "Subject out of focus".
- **Busy scenes** (crowds, markets) with many objects: objects are listed with counts; small,
  uncertain detections are not shown.
- **Shallow depth of field on purpose**: a sharp subject keeps the photo — only a soft subject with
  a clearly sharp other part is suggested.
- **No clear subject** (landscape, pattern, sky): no main subject is claimed; the focus reason is
  not applied.
- **Night, low light, silhouettes**: recognition may find less; nothing is suggested on weak
  evidence.
- **Stacks** (HDR, panoramas, brackets): judged and labelled as one unit by their best frame; focus
  brackets are exempt from focus reasons (feature 006).
- **Objects the model cannot name** (a specific flower species, a sculpture): they can still be the
  main subject (outline without a name).
- **Changed or replaced files**: analysed again; earlier answers for the old version no longer apply.
- **Face recognition off**: subjects and objects still work; persons are then just "person" objects.

## Requirements *(mandatory)*

### Functional Requirements

**Analysis**

- **FR-001**: The system MUST find, for every photo (culling unit) of an opened folder, the main
  subject (its outline in the photo, or "no clear subject") and the named objects (name, frame,
  confidence), on the user's computer only, in the background after the existing analyses, without
  slowing culling, and MUST keep the results so unchanged photos are not analysed again.
- **FR-002**: Named objects MUST come from a fixed list of everyday things (people, animals,
  vehicles, food, furniture, household and sports items, …) shown to the user in the help; objects
  below a confidence limit MUST NOT be shown or used.
- **FR-003**: No new consent is needed (no biometric data); the "person" object MUST NOT be used to
  identify anyone — identification stays with face recognition (feature 005) and its consent.

**Subject out of focus (purpose 1)**

- **FR-004**: "Subject out of focus" MUST use, in this order: found faces (feature 006 rules), else
  the main subject; it MUST be suggested only when the subject's own focus, measured on the subject,
  is soft and another part of the photo is clearly sharp, at the cautious level by default.
- **FR-005**: A sharp main subject MUST keep a photo out of "Blurred" and "Subject out of focus".
- **FR-006**: "Show why" MUST outline the subject that was judged and state its measured focus.

**Groups (purpose 2)**

- **FR-007**: Group suggestions MUST take the main subject and the named objects into account: a
  clear change of subject between neighbouring photos favours a new group, the same subject favours
  staying together. A subject change weighs in together with time and look: within a few
  seconds it splits a series only when the photos also look somewhat different; with a larger time
  gap it can split a series on its own.
- **FR-008**: Groups the user edited MUST NOT be changed; only suggested groups are refined, and
  refinement MUST keep the user's current photo and selection in place.
- **FR-009**: With subjects, grouping quality on labelled test shoots MUST NOT get worse than
  without them (no more wrong joins than today, and fewer or equal merges needed).

**Seeing and finding**

- **FR-010**: The large view MUST show the main subject's outline and the named objects' frames
  with labels together with the face frames (one key), aligned at every zoom.
- **FR-011**: The sidebar MUST list the current photo's main subject and named objects with counts.
- **FR-012**: The find field MUST offer named objects next to persons, and the gallery filter MUST
  combine objects and persons ("together" / "either") like the person filter.
- **FR-013**: Every new action MUST have a keyboard shortcut, appear in the shortcut sheet, the
  menus and the key hints; the background work MUST show in the status bar.

**Control**

- **FR-014**: The settings MUST offer to switch subject and object recognition off; switched off,
  no analysis runs, and focus reasons and grouping work as before this feature.

### Key Entities

- **Main subject**: per photo, its outline (a coarse mask) and bounding box, how clear it is, and
  — when it matches a named object — that object's name.
- **Named object**: per photo, a name from the fixed list, a frame (fraction of the photo) and a
  confidence.
- **Subject focus**: the focus of the main subject measured on the subject (like face focus in
  feature 006), with the photo's file signature.
- **Analysis record**: which photos were analysed with which version, so unchanged photos are not
  analysed again.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: On labelled test photos with a soft non-person subject and a sharp background, at
  least 80 % are suggested as "Subject out of focus"; at most 3 % of photos with a sharp subject are
  suggested (cautious level).
- **SC-002**: On labelled test shoots, group suggestions with subjects need at least 20 % fewer
  manual merges and splits than without, with no more wrong joins.
- **SC-003**: Named objects of the fixed list that are clearly visible (at least a tenth of the
  photo's width) are found in at least 85 % of cases; wrongly named objects appear in under 5 % of
  photos.
- **SC-004**: Subjects and objects of a 1,000-photo folder are found within 5 minutes on a typical
  laptop without a graphics card, while browsing and marking keep their existing speed; re-opening
  the folder shows them at once.
- **SC-005**: Filtering by an object shows the result within 1 second for 1,000 photos.

## Assumptions

- The two recognitions are small models that run on the CPU, bundled with LAICA, each with a
  licence compatible with open-source publishing (as feature 005: listed in the licence overview);
  models with copyleft licences (e.g. AGPL / GPL) are not used.
- The fixed object list is the common everyday list of about 80 kinds; specific species, products
  or landmarks are out of scope (they may still be the main subject without a name).
- Free-text search with an image-and-text model is out of scope (possible later feature).
- Calibration uses only the photos in the project's test data folder (never the user's private
  folders), labelled by the user; nothing of it is committed.
- Grouping keeps the current rules (time, look, stacks, user edits); subjects add a signal, they do
  not replace them.
- Faces (feature 005) and their consent are unchanged; the "person" object does not need consent
  because it identifies no one.
