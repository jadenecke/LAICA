# Feature Specification: Image Type Recognition (HDR, Composites, Panoramas, Brackets)

**Feature Branch**: `004-image-types`

**Created**: 2026-12-02

**Status**: Draft

**Input**: User description: "recognition of different image types: regular images, HDR, merged images (i.e. photostacks), panorama images (manual), bracketing stacks (i.e. focus bracket, iso bracket, etc.). I have added some types of images (in testdata folder), but please also look through any online documentation which you find how these image types are differentiated. I am specifically interested in fujifilm, but it would be nice if it would work also for other vendors."

## Overview

LAICA today treats every exposure as a plain photo (a JPG, a RAW, or a JPG+RAW pair). Many shoots
also contain photos that belong together in a special way or were produced in a special way:

- **In-camera composites**: an HDR photo the camera merged from several exposures, a multiple
  exposure, a pixel-shift or "Pro Focus / Pro Low-light" result, an in-camera sweep panorama.
  The camera writes one finished photo; for some modes it also keeps the source frames as
  separate files.
- **Sequences meant to be combined later** on a computer: exposure brackets (for HDR), ISO,
  white-balance, film-simulation or dynamic-range brackets, focus brackets (for focus stacking),
  and hand-held or tripod panoramas shot as several overlapping frames.

This feature lets LAICA **recognise these types**, **show them** discreetly in the gallery and
sidebar, keep the frames of a sequence **together as a stack**, and let the user **filter** by
type and **correct** what LAICA suggested. The camera's own markings are used first (Fujifilm in
depth, other makers where they mark it); where cameras do not mark a type, LAICA suggests it
from the shooting pattern and marks the result as a suggestion.

Findings that shape this spec (camera documentation and the user's sample files):

- Fujifilm marks in-camera composites in its maker notes: the picture mode (e.g. HDR, Panorama,
  Pro Focus, Pro Low-light), a composite mode (HDR, panorama, multi-exposure, Pro Focus,
  Pro Low-light) with the number of frames used, the multiple-exposure mode (additive, average,
  light, dark), pixel-shift shots, bracketing on/off with a sequence number, white-balance
  bracketing, and the drive mode (single, continuous low/high). In the user's samples the HDR
  photo (RAF and JPG) is marked "HDR, 3 frames"; a multiple exposure is a separate JPG under the
  next file number, marked "multi-exposure, 4 frames", while its four source RAFs carry no mark.
- Fujifilm does **not** mark ISO, film-simulation, dynamic-range or focus brackets as such (only
  "bracketing on" and a sequence number), and no camera marks a hand-shot panorama.
- The standard EXIF field "composite image" (not a composite / general composite / composite
  captured while shooting, with the number of source images) is written by recent cameras of
  several makers, including Fujifilm.
- Canon, Nikon, Sony, OM System (Olympus) and Panasonic mark bracketing (exposure, flash, ISO,
  white balance, D-Lighting/DRO, aperture, focus), HDR, multiple exposure, focus shift/stacking,
  pixel shift / high resolution and in-camera panoramas in their own maker notes, each with
  different names and values.

## Clarifications

### Session 2026-12-02

- Q: Is a stack culled as one unit, or do its frames stay individual photos in the gallery? → A:
  **Collapsed by default**: one tile per stack (composite, or a representative frame, on top, with
  a frame count); keep / reject applies to all frames; Enter opens the stack to judge single
  frames.
- Q: Should hand-shot panoramas be recognised from the image content in this feature? → A: **Yes**:
  frame overlap is checked with LAICA's existing local image analysis, together with timing and
  settings.
- Q: How were the photos in testdata/regular shot? → A: **Continuous burst** (Fujifilm CH; CL is
  the same): burst frames — continuous high or low — are classified as individual, plain photos,
  even though the camera sets its bracketing flag and a sequence number for them.
- Q: When a composite stack (result plus its source frames) is kept or rejected, what happens to
  the source frames? → A: The decision applies to **all frames**, result and sources alike; to
  treat them differently the user opens the stack and decides frame by frame.
- Q: How is recognition of Canon, Nikon, Sony, OM System and Panasonic files verified without
  real samples? → A: **Only generated test files** that carry each maker's documented markings;
  no real files from other makers are required.
- Q: Which photo does a closed stack show as its tile? → A: **By kind**: the result for a
  composite, the 0 EV (normally exposed) frame for an exposure bracket, the middle frame for
  other brackets and panoramas; the user can make any frame the cover per stack.
- Q: In the comparison grid, is a stack one candidate or is each frame a candidate? → A: **One
  candidate** (its cover); removing it rejects the whole stack; the comparison opened inside an
  open stack compares that stack's frames.
- Q: In the export, do a stack's frames get their own sub-folder? → A: **Yes**: every stack with
  two or more kept frames gets a sub-folder inside its group's folder (or "Singles"), named by
  kind and start time (e.g. "Exposure bracket 09-41-12"); single photos and stand-alone results
  stay loose.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - See which photos are special (Priority: P1)

When the user opens a folder, every photo that is not a plain single exposure gets a small,
discreet type badge on its thumbnail (e.g. "HDR", "MULTI", "PANO", "±EV", "FOCUS", "PIXEL
SHIFT"), and the sidebar names the type with its details (e.g. "In-camera HDR · 3 frames",
"Exposure bracket · frame 2 of 5 · −1 EV", "Multiple exposure (light) · 4 frames"). Plain photos
show nothing extra, so the gallery stays calm.

**Why this priority**: Knowing what a photo is changes how it is judged (an HDR or a bracket frame
is not a badly exposed photo); it is the basis for everything else in this feature.

**Independent Test**: Open the sample folders (HDR, merge, regular) and photos from other makers;
check that each in-camera composite shows the right type and frame count, plain and burst photos
show no badge, and nothing else in culling changes.

**Acceptance Scenarios**:

1. **Given** a Fujifilm in-camera HDR photo (RAF+JPG), **When** the folder is opened, **Then** the
   photo shows an "HDR" badge and the sidebar shows "In-camera HDR · 3 frames".
2. **Given** a Fujifilm multiple exposure (a JPG made from four RAFs), **When** the folder is
   opened, **Then** the JPG shows a "MULTI" badge with "Multiple exposure (light) · 4 frames".
3. **Given** plain photos and photos from a continuous burst, **When** the folder is opened,
   **Then** they show no type badge.
4. **Given** photos from another maker whose camera marks HDR, bracketing, panorama, focus
   stacking or multiple exposure, **When** the folder is opened, **Then** the same types are
   shown as for Fujifilm.
5. **Given** a photo from a camera LAICA has no specific knowledge of, **When** the standard EXIF
   "composite image" field says it is a composite, **Then** it is shown as a composite
   ("Composite · n frames" if the count is known).

---

### User Story 2 - Keep the frames of a sequence together as a stack (Priority: P1)

Frames that belong together are shown as one **stack**: the frames of an exposure, ISO, white-
balance, film-simulation or focus bracket; the source frames of an in-camera composite together
with the composite they produced (e.g. the four RAFs and the multiple-exposure JPG); the frames of
a panorama. A stack is shown compactly in the gallery and can be opened to see and judge each
frame. LAICA's stacks are suggestions: the user can confirm, split, merge or dissolve them, and
every change is undoable and remembered.

**Why this priority**: Constitution Principle VI: the unit of culling is the stack; deciding frame
by frame on a bracket is slow and error-prone (keeping two of five bracket frames breaks the
merge later).

**Independent Test**: Open folders with a 5-frame exposure bracket, a focus bracket, the
multi-exposure sample and a 6-frame panorama; check each forms one stack with the right members
and order, that keep/reject on the stack applies to all frames, that a frame can still be judged
individually inside the opened stack, and that splitting, merging and dissolving work and survive
reopening.

**Acceptance Scenarios**:

1. **Given** an exposure bracket of 5 frames marked by the camera, **When** the folder is opened,
   **Then** the 5 frames form one stack labelled "Exposure bracket · 5 frames (−2 … +2 EV)", in
   shooting order.
2. **Given** the multi-exposure sample (four RAFs, then the composite JPG under the next number),
   **When** the folder is opened, **Then** the composite and its four source frames form one
   stack, the composite shown on top.
3. **Given** a stack, **When** the folder is shown, **Then** the stack is one tile showing its
   cover (the result, the 0 EV frame, or the middle frame by kind) with its frame count; **When** the user keeps or rejects
   it, **Then** the decision applies to all its frames (one undoable step).
4. **Given** a stack, **When** the user opens it (Enter or double-click), **Then** its frames are
   shown individually; **When** the user rejects one frame there, **Then** only that frame is
   rejected, and the closed stack shows how many frames are kept / rejected / unmarked.
5. **Given** a suggested stack that is wrong, **When** the user splits it, merges it with the next
   stack, removes a frame from it or dissolves it, **Then** the change is shown at once, is
   undoable, and is kept when the folder is reopened.
6. **Given** a stack, **When** grouping (feature 003) runs, **Then** all frames of a stack are in
   the same group and are never split across groups.
7. **Given** a group with a bracket stack and two single photos, **When** the user opens the
   comparison, **Then** the stack is one candidate shown by its cover; removing it rejects all its
   frames; **Given** an opened stack, **When** the user opens the comparison there, **Then** the
   stack's frames are compared.

---

### User Story 3 - Recognise sequences the camera does not mark (Priority: P2)

Some cameras (and Fujifilm for ISO, film-simulation, dynamic-range and focus brackets) only mark
"bracketing on" with a sequence number, or nothing at all, and hand-shot panoramas are never
marked. LAICA recognises these from the shooting pattern and marks them as suggestions
("suggested panorama", "suggested focus bracket"):

- frames shot in quick succession whose exposure (shutter, aperture, ISO or exposure
  compensation) steps by a regular amount while the framing stays the same → exposure / ISO
  bracket;
- frames with identical exposure in quick succession whose framing stays the same but whose
  focus distance changes step by step → focus bracket;
- frames with the same focal length and exposure, taken within a short time, whose content
  overlaps with a sideways (or up/down) shift from frame to frame → panorama.

**Why this priority**: The user asked for manual panoramas and focus brackets explicitly, but
pattern-based suggestions are less certain than camera markings, so they build on US1/US2.

**Independent Test**: Use sequences without camera markings (a hand-held panorama of 6 frames, a
focus bracket, an ISO bracket, a burst of a moving subject); check that each sequence is
suggested with the right type, that bursts and unrelated photos are not, and that every
suggestion is marked as such.

**Acceptance Scenarios**:

1. **Given** 6 overlapping frames shot within a minute while turning the camera, **When** the
   folder is analysed, **Then** they are suggested as one panorama stack in shooting order, based
   on how their content overlaps (a consistent sideways or up/down shift) together with timing and
   settings.
2. **Given** 3 frames shot within 2 seconds with exposure compensation −1, 0, +1 and the same
   framing, **When** analysed, **Then** they are suggested as an exposure bracket.
3. **Given** a burst of a moving bird with identical settings, **When** analysed, **Then** no
   bracket or panorama is suggested.
4. **Given** a suggestion, **When** the user confirms it, **Then** it becomes a confirmed stack
   (no longer marked as a suggestion); **When** the user dissolves it, **Then** it is not
   suggested again for those frames.

---

### User Story 4 - Filter and find by type (Priority: P3)

The user can filter the gallery to one type (HDR / composites, brackets, panoramas, plain photos)
and jump to the next stack, by keyboard and by clicking in the sidebar, like the existing
filters. The export (feature 003) keeps every stack's files together in the same folder.

**Why this priority**: Useful once types are known, e.g. "show me all HDRs" or "check every
bracket"; not needed for the first value.

**Independent Test**: Apply each type filter by key and by click; check only matching photos or
stacks are shown and Esc clears; export a folder with stacks and check every stack's files end up
together.

**Acceptance Scenarios**:

1. **Given** a folder with plain photos, HDRs, brackets and a panorama, **When** the user filters
   by "brackets", **Then** only bracket stacks are shown; the active filter is visible and Esc
   clears it.
2. **Given** stacks in the folder, **When** the user presses the "next stack" key, **Then** the
   selection moves to the next stack.
3. **Given** a kept bracket stack, **When** the folder is exported, **Then** all its kept frames
   (with RAW, JPG and sidecars) are in one sub-folder named after the bracket inside the group's
   export folder, and the export overview shows that sub-folder.

---

### Edge Cases

- **HDR inside one RAW / one file** (Fujifilm in-camera HDR, Sony/Nikon/Panasonic HDR): a single
  item of type HDR, not a stack; the frame count is shown when the camera records it.
- **Composite saved without its sources**, or sources deleted later: the composite is shown with
  its type; a stack is only formed from the frames that are present.
- **Sources present, composite missing** (e.g. the user shot multi-exposure frames but discarded
  the composite): the frames are plain photos unless a bracket pattern applies.
- **Interrupted bracket** (fewer frames than set, e.g. 3 of 5): the stack shows the frames present
  and says it is incomplete when the camera records the planned count.
- **Two brackets back to back**: the camera's sequence numbers (restarting at 1) and the time gap
  separate them; never merged into one stack automatically.
- **Continuous burst with bracketing flag**: Fujifilm sets the bracketing flag and a sequence
  number in continuous high and low drive; such frames (no stepping of any setting) are a burst
  of individual photos, never a bracket — the user's "regular" samples are such a burst (CH).
- **Hand-held panorama shot as a burst**: a panorama may be shot in continuous drive while
  turning (the user's "mixed" sample DSCF0554–0584, 31 frames in CL, portrait). Its frames are
  plain photos individually, but the run is still suggested as a panorama stack because its
  content shifts consistently; a burst of a static scene never is.
- **Brackets the camera marks without saying which kind** (Fujifilm focus bracket: only the
  bracketing flag and sequence number, nothing stepping): the kind is taken from what changes
  between the frames; a bracket in which nothing recorded changes is a focus bracket.
- **Mixed cameras / clock offsets**: stacks never combine frames from different camera bodies.
- **Unknown maker notes or a new camera model**: no crash; the photo falls back to the standard
  EXIF composite field or to plain.
- **Rotated / portrait frames** in a panorama: still recognised as long as the overlap rule holds.
- **Filters** hiding some frames of a stack: the stack still shows that it has more frames.
- **Finalize** (feature 001): removing a rejected stack lists every frame and file of it; partial
  removal of a stack is possible and clearly shown.

## Requirements *(mandatory)*

### Functional Requirements

**Recognising types (US1)**

- **FR-001**: The system MUST classify every photo (item) as one of: plain; in-camera composite
  (with subtype HDR, multiple exposure, pixel shift / high resolution, focus stack, low-light
  stack, panorama, or general composite); or a frame of a sequence (exposure, ISO, white-balance,
  film-simulation, dynamic-range, flash, aperture or focus bracket; panorama frame; composite
  source frame).
- **FR-002**: Classification MUST use the camera's own markings first: Fujifilm in depth (picture
  mode, composite mode and frame counts, multiple-exposure mode, pixel shift, bracketing flag and
  sequence number, white-balance bracketing, drive mode); Canon, Nikon, Sony, OM System/Olympus
  and Panasonic for the types their maker notes mark; and the standard EXIF composite-image field
  for any maker.
- **FR-003**: Classification MUST work for JPG-only, RAW-only and JPG+RAW items, reading the
  markings from whichever file carries them; the two files of a pair MUST never get different
  types.
- **FR-004**: Plain photos and frames of a continuous burst (e.g. Fujifilm continuous high or low,
  even with the camera's bracketing flag and sequence number set) MUST be classified as plain,
  individual photos and show no type marking.
- **FR-005**: The gallery MUST show a small type badge on each non-plain photo or stack, and the
  sidebar MUST show the type in words with its details (frame count, position in the sequence,
  exposure step or mode where known), and whether it came from the camera or is a suggestion.
- **FR-006**: Reading type information MUST NOT slow down opening a folder beyond the existing
  budgets; it is read with the other metadata and remembered for unchanged files.

**Stacks (US2)**

- **FR-007**: The system MUST form stacks from frames that belong together: bracket frames of one
  sequence, the source frames of an in-camera composite together with the composite, and panorama
  frames. Stack members are kept in shooting order; a composite is shown on top of its sources.
- **FR-008**: A composite saved under a separate file (e.g. Fujifilm multiple exposure) MUST be
  linked to its source frames when they are present: the frames immediately before it from the
  same camera, matching the recorded frame count and settings.
- **FR-009**: A stack MUST be shown collapsed as one gallery tile by default, with a frame count,
  and MUST be openable to view and judge each frame (keyboard: enter / leave stack, Principle
  VII). The tile shows the stack's cover: by default the result for a composite, the 0 EV frame
  for an exposure bracket, the middle frame for other brackets and panoramas; the user can make
  any frame the cover (key and menu, undoable, remembered).
- **FR-010**: Keep, reject, clear and rating on a closed stack MUST apply to all its frames as one
  undoable step — for a composite stack this includes the result and all its source frames alike; inside an opened stack they apply to the selected frames; a closed stack MUST
  show how many of its frames are kept / rejected / unmarked.
- **FR-011**: The user MUST be able to confirm, split, merge, remove a frame from, or dissolve a
  stack; every change is undoable (shared history) and stored in LAICA's catalog, and automatic
  recognition MUST NOT override it.
- **FR-012**: A stack MUST never be split across groups (feature 003); grouping treats a stack's
  frames as one unit.
- **FR-012a**: In the comparison grid (feature 003) a closed stack MUST be one candidate shown by
  its cover; removing it rejects all its frames (one undoable step); finishing with Enter keeps
  all frames of the remaining stacks. Opening the comparison inside an open stack MUST compare
  that stack's frames.
- **FR-013**: Frames of different camera bodies MUST never form one stack.

**Pattern-based suggestions (US3)**

- **FR-014**: The system MUST suggest exposure / ISO brackets from frames shot in quick succession
  (within the camera's sequence numbering or a few seconds) whose exposure steps regularly while
  the framing stays the same.
- **FR-015**: The system MUST suggest focus brackets from frames with identical exposure in quick
  succession whose framing stays the same while the recorded focus distance (or focus position)
  changes step by step.
- **FR-016**: The system MUST suggest panoramas from frames shot within a short time with the
  same focal length and exposure whose image content overlaps with a consistent shift from frame
  to frame, judged locally on the user's computer from the photos themselves.
- **FR-017**: Pattern-based stacks MUST be marked as suggestions until confirmed; a dissolved
  suggestion MUST NOT be suggested again for the same frames.
- **FR-018**: When the evidence is ambiguous, the system MUST prefer no stack over a wrong stack
  (bursts are never brackets).

**Filters, navigation, export (US4)**

- **FR-019**: The gallery MUST offer filters by type (composites/HDR, brackets, panoramas, plain),
  by keyboard and in the sidebar, combinable with the existing filters; Esc clears.
- **FR-020**: The user MUST be able to jump to the next / previous stack by keyboard.
- **FR-021**: Export and Finalize MUST keep all files of all frames of a stack together and list
  them. In the export, every stack with two or more kept frames MUST get its own sub-folder inside
  its group's folder (or "Singles"), named by kind and start time (e.g. "Exposure bracket
  09-41-12", made safe and unique like group folders); a stack with one kept frame and single
  photos stay loose in the group folder.

**Across the feature**

- **FR-022**: Every new action MUST have a keyboard shortcut in the registry, appear in the
  shortcut sheet, searchable list, key hints and right-click menu where relevant.
- **FR-023**: The camera-specific knowledge (which marking means which type, per maker) MUST be
  documented in one place and covered by tests with sample files of each supported maker
  (constitution: stack detection tested with representative samples).

### Key Entities

- **Image type**: the kind of a photo: plain, in-camera composite (subtype, frame count, mode),
  or sequence frame (sequence kind, position, step); source: camera marking or suggestion.
- **Stack**: an ordered set of items that belong together (bracket, panorama, composite with
  sources); kind, members in shooting order, cover item (default by kind, user-changeable), origin (camera / suggested / user-confirmed
  / user-edited); every item is in at most one stack; a stack lies within one group.
- **Type evidence**: what the classification is based on (which camera marking or which pattern),
  shown to the user and stored with the result for unchanged files.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: On the user's sample folders (HDR, merge, regular, mixed) every photo gets the
  expected type and stack — 100 % correct: both HDRs "HDR · 3 frames", the multi-exposure JPG
  "multiple exposure · 4 frames" stacked with its four sources, the burst photos plain, and in
  "mixed" every entry of its reference list (quickstart.md: 21 stacks with 185 frames, 39 single
  photos) — singles, in-camera HDRs and panoramas, CL / CH bursts, the AE, ISO, film-simulation,
  white-balance, dynamic-range and five focus brackets, and the hand-held panorama.
- **SC-002**: On generated test files that carry the documented markings of Canon, Nikon, Sony,
  OM System and Panasonic (bracket, HDR, panorama, focus stacking, multiple exposure), 100 % of
  photos get the right type and stack. Real files of these makers are not part of acceptance.
- **SC-003**: Pattern-based suggestions on a reference set of unmarked sequences (hand-held
  panoramas, focus brackets, ISO brackets) and of non-sequences (bursts, walks): at least 80 % of
  real sequences suggested correctly, at most 5 % of suggested stacks wrong.
- **SC-004**: Opening a folder of 1,000 photos is not measurably slower than before (within the
  existing load budgets); types appear together with the other photo information.
- **SC-005**: Keeping or rejecting a 5-frame bracket takes one action; entering a stack, judging a
  frame and leaving it takes at most three key presses, without the mouse.
- **SC-006**: 100 % of user corrections to stacks survive closing and reopening the folder.

## Assumptions

- The user's "regular" sample photos (bracketing flag on, sequence numbers 1 and 2, drive mode
  continuous high, identical settings) come from a continuous burst (confirmed) and are plain
  photos.
- The user's "mixed" folder (224 photos, X-T5) contains every in-camera bracketing mode, in-camera
  HDRs and panoramas, CL / CH bursts and one hand-held panorama; it is the Fujifilm reference set
  for detection and threshold calibration (not committed). Other makers are covered by
  generated test files with their documented markings only (clarified); how well LAICA works on
  their real files is not verified in this feature.
- Recognising specific subjects or scene content ("image recognition") is a later feature; this
  feature uses camera markings, timing, settings and simple image comparison only.
- LAICA does not merge HDRs, panoramas or focus stacks itself; it recognises, groups and helps
  cull them, and exports the frames for other software.
- Maker-note knowledge comes from public documentation of camera metadata (as used by widely
  used metadata tools) and from sample files; types a camera does not record are only suggested.
- Video files, drone formats and smartphone "live/burst" containers are out of scope.
- Existing behaviour stays: JPG+RAW pairs are one item; groups, comparison, export, filters and
  Finalize keep working; stacks add to them.
