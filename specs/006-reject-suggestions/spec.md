# Feature Specification: Suggested Rejects

**Feature Branch**: `006-reject-suggestions`

**Created**: 2026-12-03

**Status**: Draft

**Input**: User description: "I would like a feature which suggest images to remove (i.e. a
seperate group or something similar) because they are all black, subject is out of focus, image is
blury, etc. Please come up with additional artifacts for which images may be rejected (if you can
think of any additional). The feature should be such that i do not need to manully reject on all
the images, but also it should not automatically delete them, and it should be easy to put them
back into the accepted or unrated group and they should join back into the present grouping
structure (i.e. if i want to keep an image it should go back into the group it belongs and not
into an ungrouped structure, unless it would be ungrouped previously of course). Err on the side
of not throwing out images, rather then throwing out to many, but some mistakes are ok"

## Overview

Every shoot contains frames nobody wants: the lens cap was still on, the flash did not fire, the
camera shook, focus landed on the background instead of the face, someone blinked. Finding them
one by one is tedious. LAICA looks at every photo on the user's own computer, collects the
obvious failures in one place — **"Suggested to remove"** — each with the reason in plain words,
and lets the user reject them all in one step, or take back the ones worth keeping.

LAICA only suggests (constitution Principle II): a suggestion is never a reject. Nothing is
rejected, moved or deleted until the user says so, and files are only removed after the existing
finalize overview (Principle III). Suggestions are deliberately cautious: a missed bad frame costs
the user a key press later, a wrongly suggested good frame costs trust.

Taking a photo back out of "Suggested to remove" returns it to exactly where it was: its own
photo group (feature 003) and stack (feature 004) — a single stays a single.

### Reasons LAICA can suggest

From the user's description:

1. **Black frame** — the photo is (nearly) completely black: lens cap on, shutter or flash
   misfire.
2. **Blurred photo** — the whole photo is unsharp: camera shake, motion blur, or focus missed
   everywhere.
3. **Subject out of focus** — **no** face in the photo is sharp while something else in the photo
   is clearly sharp (focus hit the background or foreground). Faces come from feature 005. One
   sharp face is enough to keep the photo out of this reason, whether it is the largest face or a
   smaller face further back (a soft face in front of a sharp one is normal depth of field). The
   camera's recorded focus point is **not** used: with focus-and-recompose (focus in the centre,
   then shift the camera) it no longer marks where the subject is.

Additional reasons proposed for this feature:

4. **White frame** — (nearly) completely white or blown out: flash at full power at close range,
   extreme overexposure.
5. **Badly exposed** — very large parts of the photo are pure black or pure white with no detail
   left, far beyond what editing can recover (photos that are merely dark or bright are not
   suggested).
6. **Accidental shot** — almost no content: the inside of a bag, the ground, a hand or finger
   over the lens, a frame shot while lifting the camera (very low detail and contrast across the
   whole frame, usually also unsharp).
7. **Eyes closed** — every found face in the photo has its eyes closed (only when face recognition
   is on; a group photo where one person blinks is not suggested by this reason).
8. **Weaker near-duplicate** — in a burst of almost identical frames, a frame that is clearly less
   sharp than another frame of the same moment. **Off by default**; switched on for the whole
   folder in the settings or for **one group** from the group's right-click menu. These frames stay
   in their group with a "suggested reject" tab instead of moving to "Suggested to remove" (see
   User Story 5).

Considered and **not** proposed (too subjective or too error-prone to suggest safely): tilted
horizon, image noise, composition, people cut off at the frame edge, lens flare, a strap or finger
only at the edge of the frame. They may be revisited in a later feature.

## Clarifications

### Session 2026-12-03

- Q: Should "weaker near-duplicate" be part of this feature? → A: **Yes, off by default**; in
  addition the user can **switch it on for one group** (right-click on the group, or a key). Its
  suggestions are **not** moved to "Suggested to remove": the frames **stay in their group** and
  get a visible "suggested reject" tab (marker) with the reason; the user confirms them for the
  group in one step or takes single frames back.
- Q: Where are confirmed (rejected) suggestions shown? → A: They **stay in "Suggested to remove",
  marked as rejected**, so that section shows everything that came from suggestions and will go at
  finalize; the groups keep only photos the user is still deciding on or keeps.
- Q: Where does the "Suggested to remove" section sit in the gallery? → A: **At the end, after the
  last group** (in the gallery and the group gallery); a key jumps to it.
- Q: Should photos with a star rating be left out of the suggestions? → A: **No**: rated photos can
  be suggested like any other; their rating stays visible on the tile in the section.
- Q: How are the photos inside "Suggested to remove" ordered? → A: **By reason**, with a small
  heading per reason in the order of the reason list (black, blurred, subject out of focus, white,
  badly exposed, accidental, eyes closed), in time order within each; a photo with several reasons
  appears once, under its first reason in that order, with all its reasons on the tile.
- Q: Which face decides "Subject out of focus" — and may the camera's focus point be used? → A:
  **Any sharp face** keeps the photo out of this reason (a soft large face in front of a sharp
  smaller face further back is fine); the reason applies only when **every** usable face is soft
  while something else is sharp. The **focus point is not used**, because the user focuses and
  recomposes (focus fixed, camera shifted sideways / up / down), so it does not mark the subject.
- Change request (user feedback after use): sharpness is judged by **how steep the edges are** (edge
  acuity), not by how strong — bokeh lights and grain no longer decide; "Badly exposed" judges the
  **bright end** of the photo (night shots are mostly black on purpose); the sidebar gets a
  **histogram** of the current photo.
- Implementation note (T046): **"Eyes closed" is left out** of this feature — no closed-eye model
  with a clearly permissive licence (model and training data) was found; it can be added later.
- Change request: a **sharpness mask** overlay in the large view and the comparison view shows
  which areas of a photo are sharp (for any photo, not only suggested ones), switched on and off
  with one key (User Story 6).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Clear out the obvious failures in one step (Priority: P1)

The photographer opens a folder of 800 photos. While they start culling, LAICA analyses the
photos in the background. A "Suggested to remove" section appears and fills up: 23 photos, each
with a short reason ("Black frame", "Blurred"). The photographer scrolls through the section,
sees that all of them are useless and rejects all 23 with one key press. They never had to
look for these frames in the groups.

**Why this priority**: This is the core value: no manual hunt for failed frames, no automatic
decision.

**Independent Test**: Open a folder containing a few black, white and strongly blurred frames
among sharp ones; check the failed frames appear in "Suggested to remove" with their reasons,
the sharp ones do not, nothing is marked as rejected until the user acts, and one action rejects
all suggested photos (one undo restores them).

**Acceptance Scenarios**:

1. **Given** a folder with black, white and strongly blurred frames, **When** the analysis has
   finished, **Then** these frames are listed in "Suggested to remove", each with its reason(s),
   and none of them is marked as rejected.
2. **Given** the analysis is still running, **When** the user culls, **Then** culling is as fast as
   without this feature and suggestions appear as they are found.
3. **Given** 23 suggested photos, **When** the user chooses "Reject all suggested", **Then** all
   23 are marked as rejected in one step, a message states the number, and one undo brings back
   the previous state.
4. **Given** a photo the user has already marked keep (or rejected), **When** the analysis finds a
   problem, **Then** it is not added to "Suggested to remove" (the user's decision wins).
5. **Given** suggested photos the user has not decided on, **When** the user opens the finalize
   overview, **Then** they are not counted as rejected and not removed; the overview mentions how
   many suggestions are still open and offers to review them.

---

### User Story 2 - Put a good photo back where it belongs (Priority: P1)

Among the suggestions is a deliberately blurred panning shot the photographer likes. They mark it
keep (or just "not a reject"). The photo disappears from "Suggested to remove" and shows up again
in its group, at its place in time, next to the other frames of that moment. It is not suggested
again.

**Why this priority**: Mistakes are expected; taking a photo back must be instant and must not
break the group structure the user has built.

**Independent Test**: Group a folder (feature 003), let a photo of a group and a single photo be
suggested, take both back (one as keep, one as unmarked) and check each returns to its previous
place — the grouped one into its group, the single as a single — and is not suggested again after
re-opening the folder.

**Acceptance Scenarios**:

1. **Given** a suggested photo that belongs to group "Ceremony", **When** the user marks it keep,
   **Then** it leaves "Suggested to remove" and appears in "Ceremony" at its place in time, marked
   keep.
2. **Given** a suggested photo, **When** the user chooses "Not a reject" (dismiss), **Then** it
   returns to its group unmarked.
3. **Given** a suggested single photo (in no group), **When** it is taken back, **Then** it is
   shown as a single again, not added to any group.
4. **Given** the user merged, split or renamed groups while a photo was in "Suggested to remove",
   **When** the photo is taken back, **Then** it appears in the group that contains it now.
5. **Given** a photo taken back, **When** the folder is analysed again or re-opened, **Then** it
   is not suggested again for the same reason (unless the photo file changed).
6. **Given** a taken-back photo, **When** the user presses undo, **Then** it returns to
   "Suggested to remove".

---

### User Story 3 - Check why a photo is suggested (Priority: P2)

The photographer is unsure about a "Subject out of focus" suggestion. In the large view, LAICA
shows the reason and where it looked: the face is soft while the wall behind is sharp. The
photographer zooms in, agrees, and rejects it; for another one they disagree and take it back.

**Why this priority**: Trust: a reason the user can verify makes bulk rejection safe.

**Independent Test**: Open a suggested photo in the large view and check the reason and the
checked area are shown; step through suggestions only with the keyboard.

**Acceptance Scenarios**:

1. **Given** a suggested photo in the large view, **When** it is shown, **Then** its reason(s)
   are visible in words and visibly distinct from a user decision.
2. **Given** a "Subject out of focus" suggestion, **When** the user asks for details, **Then** the
   faces that were checked (and the sharpest area of the photo) are marked on the photo.
3. **Given** suggestions exist, **When** the user presses the "next suggestion" key, **Then** the
   next suggested photo is selected, in gallery and large view.

---

### User Story 4 - Choose how cautious LAICA is (Priority: P3)

A wedding photographer wants only the certain failures; a sports photographer wants LAICA to be
more eager. In the settings they choose how cautious suggestions are and switch single reasons
on or off (for example "Eyes closed" off for portraits with closed eyes on purpose).

**Why this priority**: The default must suit most users; adjusting it is a refinement.

**Independent Test**: Change the level and switch a reason off; check the number of suggestions
changes accordingly at once, without analysing the photos again.

**Acceptance Scenarios**:

1. **Given** the default level "cautious", **When** the user switches to "normal", **Then** more
   borderline photos are suggested, immediately.
2. **Given** a reason is switched off, **When** the folder is shown, **Then** no photo is suggested
   for that reason alone; photos with another active reason stay suggested.
3. **Given** suggestions are switched off completely, **When** a folder is opened, **Then** no
   "Suggested to remove" section is shown and no analysis for it runs.

---

### User Story 5 - Thin out a burst inside its group (Priority: P3)

A sports photographer has a group of 40 near-identical frames of one jump. They right-click the
group and choose "Suggest weaker duplicates in this group". The frames stay where they are; the
softer duplicates get a "suggested reject" tab naming the sharper frame they lose to. The
photographer looks over the group, takes two frames back, and rejects the rest of the marked
frames of that group with one key press.

**Why this priority**: Valuable for burst-heavy shoots, but it can suggest many frames, so it is
opt-in and works where the user already compares frames: inside the group.

**Independent Test**: In a group of near-identical frames of different sharpness, switch the
reason on for that group only; check the softer frames get the tab and stay in the group, other
groups get no such tabs, nothing is rejected until the user confirms, and one action rejects the
marked frames of that group.

**Acceptance Scenarios**:

1. **Given** the reason is off, **When** the user chooses "Suggest weaker duplicates in this
   group" on a group (right-click or key), **Then** only that group's weaker duplicates get the
   "suggested reject" tab, and they stay in the group at their place.
2. **Given** marked frames in a group, **When** the user chooses "Reject marked duplicates of this
   group", **Then** they are rejected in one undoable step and remain in the group, shown as
   rejected.
3. **Given** a marked frame, **When** the user takes it back ("Not a reject", keep or unmarked),
   **Then** the tab disappears and it is not marked again for this reason.
4. **Given** the switch is on for a group, **When** the user switches it off for that group,
   **Then** the open tabs of that group disappear (confirmed rejects stay rejected).
5. **Given** the sharpest frame of a burst, **When** the reason is on, **Then** it is never marked;
   at least one frame of every set of near-duplicates stays unmarked.

---

### User Story 6 - See which areas are sharp (Priority: P2)

While checking a portrait, the photographer presses one key in the large view: a coloured mask
lies over the photo wherever it is sharp — the eyelashes and the earring light up, the nose tip
does not. In the comparison view the same key shows the mask on all four photos, so the sharpest
frame of a burst is visible at a glance. The mask follows zooming and panning; pressing the key
again hides it.

**Why this priority**: It makes every sharpness judgement — LAICA's and the user's own — quick to
check, for every photo, and turns "Subject out of focus" from a claim into something visible.

**Independent Test**: Open a photo with a sharp subject on a blurred background in the large view,
switch the mask on, and check the sharp subject is covered and the blurred background is not; zoom
in and check the mask stays aligned; switch it off.

**Acceptance Scenarios**:

1. **Given** a photo in the large view, **When** the user presses the mask key, **Then** a
   semi-transparent coloured mask marks the sharp areas within a moment, without blocking browsing,
   and the photo stays visible underneath.
2. **Given** the mask is on, **When** the user zooms, pans or moves to the next photo, **Then** the
   mask stays aligned and is shown for the new photo (it stays on until switched off).
3. **Given** the comparison view, **When** the mask is on, **Then** each of the photos shows its
   own mask.
4. **Given** a photo with nothing sharp, **When** the mask is on, **Then** almost nothing is marked
   and a short note says "No sharp areas found".
5. **Given** the mask, **When** the photo is shown, **Then** the photo file is not changed and
   nothing is written into the photo folder.

---

### Edge Cases

- **Intentionally dark or bright photos** (night sky, low-key portrait, silhouettes, snow, high-key
  studio): photos with real detail are not black / white frames; the cautious default only
  suggests frames with (almost) no detail at all.
- **Exposure brackets and HDR stacks** (feature 004): their frames are dark or bright on purpose;
  exposure reasons are never applied to single frames of a bracket, only to the stack as a whole
  (judged by its best frame).
- **Panorama frames**: a frame of only sky or water has little detail on purpose; "Accidental shot"
  is not suggested for frames of a panorama stack.
- **Intentional blur** (panning, long exposure, shallow depth of field with a sharp subject,
  creative defocus): the cautious default only suggests photos without any sharp area; a sharp
  subject on a blurred background is fine.
- **Closed stacks** are suggested and taken back as one unit (the stack), not frame by frame.
- **No usable face** (none found, or all too small): "Subject out of focus" cannot be judged and is
  not suggested; the other reasons still apply.
- **Several faces at different distances**: one sharp face is enough — the photo is not suggested
  for "Subject out of focus", even if a larger face in front is soft.
- **Focus and recompose** (focus locked in the centre, camera shifted so the subject sits at a
  side, top or bottom): the subject is found where it is in the photo (faces), never assumed at the
  camera's focus point, so these photos are judged like any other.
- **Face recognition off or not allowed**: "Subject out of focus" and "Eyes closed" are not
  available; the other reasons still apply. No face data is created by this feature.
- **Unreadable or missing files**: not analysed, never suggested.
- **Photo changed on disk** (edited, replaced): the analysis is repeated; earlier "not a reject"
  answers for the old version no longer apply.
- **Several reasons** for one photo: all are listed; the photo appears once.
- **Filters active** (rating, type, person): the section respects the filters like the groups do.
- **Huge folders** (10,000+ photos): the analysis runs in the background and is cached; culling
  stays responsive.
- **Re-analysis after an update of the rules**: suggestions the user already confirmed or dismissed
  are kept as decided.

## Requirements *(mandatory)*

### Functional Requirements

**Analysis**

- **FR-001**: The system MUST analyse every photo (stack) of an opened folder in the background for
  the reasons listed in the Overview, on the user's computer only, without blocking culling, and
  MUST cache the results so unchanged photos are not analysed again.
- **FR-002**: The system MUST NOT suggest a photo that the user has already marked keep or reject.
  A star rating does not prevent a suggestion; the rating stays visible in the section and is kept
  when the photo is taken back.
- **FR-003**: Each suggestion MUST state every reason that applies in plain words; the reasons and
  the analysis MUST be explainable to the user (what was measured, where).
- **FR-004**: The default level MUST be cautious: only photos that are clearly failed are suggested.
  Measured on a reference set, at most 3 % of the photos a user wants to keep may be suggested.
- **FR-005**: Exposure reasons MUST NOT be applied to single frames of an exposure bracket or HDR
  stack, and "Accidental shot" MUST NOT be applied to frames of a panorama stack.
- **FR-006**: "Subject out of focus" MUST only be suggested when at least one usable face was found
  (face recognition on), **none** of the usable faces is sharp (a face counts as sharp when its
  sharpest part is), and another part of the photo is clearly sharp. The camera's recorded focus
  point MUST NOT be used to locate the subject (focus-and-recompose).
- **FR-007**: "Eyes closed" MUST only be available when face recognition (feature 005) is on and
  allowed; it MUST only be suggested when every found face in the photo has closed eyes.

**The "Suggested to remove" section**

- **FR-008**: Suggested photos MUST be shown together in a separate "Suggested to remove" section
  **at the end of the gallery, after the last group** (also in the group gallery), with the number
  of photos and their reasons; while a photo is in this section it is not shown in its group.
  Inside the section, photos are ordered by reason under a small heading per reason (reason-list
  order), in time order within a reason; a photo with several reasons appears once, under the first
  of its reasons, showing all of them. Rejected suggestions stay under their heading, shown as
  rejected.
- **FR-009**: A suggestion MUST be visibly different from a user's reject (Principle II) in the
  gallery, the large view and the sidebar.
- **FR-010**: Suggesting a photo MUST NOT change its group or stack membership; the photo keeps
  its group, its place in time and its stack.
- **FR-011**: The user MUST be able to reject all suggested photos (respecting active filters) with
  one action, and to reject single or selected suggestions; each action is one undoable step.
  Rejected suggestions MUST stay in the "Suggested to remove" section, shown as rejected (open and
  rejected suggestions visibly distinct); they still keep their group membership.
- **FR-011a**: A photo the user rejects in its group by hand (not from a suggestion) MUST stay in its
  group as today; only suggested photos are shown in the section.
- **FR-012**: The user MUST be able to take a photo back ("Not a reject", or marking it keep or
  unmarked) with one key; it then returns to the group that contains it (or stays a single if it
  is in no group), at its place in time, with the chosen mark; one undoable step.
- **FR-013**: A photo taken back MUST NOT be suggested again for the same reasons unless the photo
  file changes; this answer MUST be stored with the folder's culling state.
- **FR-014**: The user MUST be able to jump to the section and step through the suggestions with
  the keyboard (next / previous suggestion) in the gallery and the large view.
- **FR-015**: The sidebar MUST show the number of open suggestions and offer a filter "Suggested to
  remove" alongside the existing filters.

**Weaker near-duplicates (per group)**

- **FR-015a**: "Weaker near-duplicate" MUST be off by default; the user MUST be able to switch it on
  for the whole folder (settings) and for a single group (the group's right-click menu and a
  keyboard shortcut), and off again; the per-group choice MUST be stored with the folder's culling
  state.
- **FR-015b**: Frames suggested for this reason MUST stay in their group at their place, with a
  visible "suggested reject" tab stating the reason and the sharper frame it was compared with;
  they MUST NOT be moved to "Suggested to remove".
- **FR-015c**: The user MUST be able to reject all marked frames of a group with one undoable action;
  rejected frames stay in the group, shown as rejected. Single frames can be taken back as in
  FR-012 (the tab disappears; not marked again for this reason unless the file changes).
- **FR-015d**: Within every set of near-identical frames, the sharpest frame MUST never be marked;
  frames the user marked keep MUST never be marked.

**Removal and safety**

- **FR-016**: Suggestions MUST never be applied, rejected, moved or deleted without an explicit
  user action (Principle II, III); closing the folder or the app keeps them as open suggestions.
- **FR-017**: The finalize overview and the export MUST treat open suggestions as not rejected;
  the finalize overview MUST state how many suggestions are still open and offer to review them
  before continuing.

**Control**

- **FR-018**: The settings MUST offer the level ("cautious" default, "normal", "off") and an on /
  off switch per reason; changes MUST take effect at once without analysing again.
**Sharpness mask**

- **FR-019a**: The large view and the comparison view MUST offer a sharpness mask overlay for any
  photo (suggested or not), switched on and off with one key; the choice MUST be remembered between
  sessions.
- **FR-019b**: The mask MUST mark sharp detail at a resolution fine enough to tell the eyes from the
  ears of a portrait at screen size, as a semi-transparent colour over the photo, and MUST stay
  aligned when zooming and panning.
- **FR-019c**: The mask MUST be computed in the background from the photo's preview (on demand for
  the shown photo, prefetched for neighbours while it is on), MUST NOT slow down browsing, and MUST
  use the same notion of "sharp" as the suggestions, so a "Subject out of focus" photo visibly shows
  its sharp areas elsewhere.
- **FR-019d**: The mask's colour MUST be visible on both bright and dark photos (an option offers
  two colours) and MUST be clearly distinct from face frames and suggestion markers.

- **FR-019**: Every new action MUST have a keyboard shortcut, appear in the shortcut sheet, the
  menus and the key hints, and be undoable where it changes a decision.

### Key Entities

- **Quality analysis**: the cached measurements of one photo (sharpness overall and per region,
  sharpness at the subject, exposure distribution, detail / contrast, eyes open per face), with
  the photo's file signature and the analysis version.
- **Group duplicate switch**: per group, whether "weaker near-duplicate" is on (stored with the
  folder's culling state; follows the group through renames; merging takes it on if either was on).
- **Removal suggestion**: a photo (stack) with one or more reasons and a strength per reason;
  state open, confirmed (rejected by the user) or dismissed (taken back). Derived from the quality
  analysis and the current level and reason switches.
- **Reason**: one of the listed failures, with a plain-language label, an on / off switch and the
  level-dependent limits.
- **Dismissal**: the user's "not a reject" answer for a photo and its reasons, stored with the
  folder's culling state; invalidated when the photo file changes.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: On a reference set of clearly failed frames (black, white, strongly blurred,
  accidental), at least 90 % are suggested at the default level.
- **SC-002**: At the default level, at most 3 % of the photos a user keeps are suggested, and at
  least 85 % of all suggestions are photos the user agrees to reject.
- **SC-003**: Handling 100 suggestions (review and reject all) takes under 2 minutes; taking a
  photo back takes one key press.
- **SC-004**: 100 % of photos taken back reappear in the group that contains them (or as singles if
  they were singles); none land in a different group or among the singles by mistake.
- **SC-005**: No photo is ever rejected, moved or deleted without an explicit user action (0
  automatic decisions in all tests).
- **SC-006**: While the analysis runs, browsing and marking photos keep the existing speed budgets;
  suggestions for a 1,000-photo folder are complete within 5 minutes on a typical laptop without a
  graphics card, and re-opening the folder shows them at once (cached).
- **SC-007**: The sharpness mask appears within half a second of switching it on (or of moving to
  the next photo while it is on) and covers the sharp areas a photographer points out on test
  photos (sharp subject on a blurred background) with no visible misalignment at any zoom.

## Assumptions

- The existing decisions are keep, reject and unmarked (feature 001); "accepted or unrated" in the
  description means keep or unmarked.
- Suggestions are made per culling unit: a JPG+RAW pair or a closed stack counts once
  (constitution Principle VI).
- Sharpness is judged on the best available preview (embedded JPEG or paired JPEG) at a reduced
  size; a full RAW decode is not needed for these reasons.
- The subject is defined by found faces only. Photos without faces (landscapes, products) can be
  suggested as "Blurred" (nothing sharp) but not as "Subject out of focus".
- Calibration of the limits on the user's own photos (with a few labelled failed frames) is done at
  the end of the feature, as in feature 005; until then the limits are provisional and cautious.
- All analysis runs on the CPU within the existing background analysis (after the photo
  descriptors of feature 003); no network access and no new data leaves the computer.
- "Suggested to remove" is a view of the folder, not a group: it is never exported as a folder and
  does not appear in the group list.
