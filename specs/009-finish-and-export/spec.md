# Feature Specification: Finish and Export

**Feature Branch**: `009-finish-and-export`

**Created**: 2026-12-08

**Status**: Draft

**Input**: User description (feedback from the feature 008 walkthrough, recorded in
`specs/008-cleanup-polish/checklists/validation.md`): "zoom individual image like in the full
gallery should be possible in group compare; auto advance should advance to next unrated image and
skip rated; Export and finalize should be the same step and should be possible for individual
groups if all images are rejected or accepted; all image names should get a name-prefix …".
Follow-up answers: prefix = date + number, added on export; auto-advance skips decided photos;
unmarked photos stay in place at export; a new feature 009.

## Clarifications

### Session 2026-12-08

- Q: How are the prefix numbers counted? → A: One running number for the whole export folder, not
  restarting per day; within one finish in capture order; a later finish into the same folder
  continues after the highest number already used there.

## Overview

Four changes to how a shoot is culled and finished:

1. **Comparison: zoom each photo on its own.** In the comparison view each photo zooms and pans
   by itself, as in the large view. Today one zoom is shared by all photos.
2. **Auto-advance skips decided photos.** After Keep or Reject, the selection moves to the next
   photo that is neither kept nor rejected. Stars do not count as a decision.
3. **One finish step: export and finalize together.** One overview shows all three outcomes:
   kept photos are moved to the export folder, rejected photos go to the Trash, unmarked photos
   stay in the shoot folder. One confirmation. The step is available for the whole folder and
   for a single group whose photos are all decided.
4. **Exported files get a date + number prefix**, e.g. `2026-06-01_0001_DSCF1234.RAF`. Only the
   exported copies get the prefix; nothing in the shoot folder is renamed.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Finish a shoot in one step (Priority: P1)

The user has culled a shoot. They open the finish overview once. It lists the kept photos with
their export folders and new names, the rejected photos (every file) that will go to the Trash,
and the number of unmarked photos that stay. They check it, confirm once, and the shoot is done.

**Why this priority**: Today finishing takes two separate steps (Finalize, then Export) in two
overviews; the user asked for one. It is the end of every culling session.

**Independent Test**: Mark photos as kept, rejected and unmarked, open the finish overview,
confirm, and check: kept photos are in the export folder, rejected ones in the Trash, unmarked
ones still in the shoot folder.

**Acceptance Scenarios**:

1. **Given** a shoot with kept, rejected and unmarked photos, **When** the user opens the finish
   overview, **Then** it shows three sections: "Export" (kept photos by folder, with counts and
   size), "Move to Trash" (every file of every rejected photo, with counts and size) and "Stay
   in the shoot folder" (the number of unmarked photos, with a way to show them).
2. **Given** the finish overview, **When** the user confirms, **Then** kept photos are moved to
   the export folder, rejected photos go to the Trash, unmarked photos are untouched, and one
   summary reports what happened.
3. **Given** the finish overview, **When** the user cancels, **Then** no file is moved, renamed or
   removed.
4. **Given** nothing is rejected, **When** the user finishes, **Then** only the export runs (no
   Trash section is needed and the step is not blocked).
5. **Given** nothing is kept, **When** the user finishes, **Then** only the Trash part runs (no
   export folder is needed).
6. **Given** the user wants to keep the rejected photos for now, **When** they switch off the
   Trash part in the overview, **Then** only the export runs, and vice versa for the export part.
7. **Given** the overview, **When** the user unticks single files or takes a photo out of the
   Trash set, **Then** those files stay in the shoot folder (as in today's finalize overview).

---

### User Story 2 - Finish one group (Priority: P1)

While culling group by group, the user has decided every photo of a group (each kept or
rejected). They finish just that group: its kept photos are exported, its rejected photos go to
the Trash, and the group leaves the gallery. They carry on with the next group.

**Why this priority**: The user asked for this explicitly; it lets them clear the shoot
progressively and see what is left.

**Independent Test**: In a shoot with two groups, decide every photo of the first group, finish
that group, and check that only its photos were exported or trashed and the second group is
unchanged.

**Acceptance Scenarios**:

1. **Given** a group whose photos are all kept or rejected, **When** the user chooses "Finish this
   group" (key or menu, in the group gallery, the large view or the comparison), **Then** the
   finish overview opens with only that group's photos.
2. **Given** a group with at least one unmarked photo, **When** the user tries to finish it,
   **Then** the action is unavailable and a short message says how many photos of the group are
   still undecided (with a way to go to the first one).
3. **Given** a group was finished, **When** the user finishes another group into the same export
   folder, **Then** the photos join the existing folders there (as repeated exports do today) and
   the numbering continues without clashes.
4. **Given** a group was finished, **When** the user looks at the gallery, **Then** that group's
   photos are no longer shown and the culling progress counts only the remaining photos.

---

### User Story 3 - Exported files carry a date + number prefix (Priority: P2)

Exported files are named `<capture date>_<number>_<original name>`, e.g.
`2026-06-01_0001_DSCF1234.RAF`, so they sort in shooting order in any file browser and names from
different cameras or card resets never collide.

**Why this priority**: The user asked for it; it makes the exported folders tidy. It depends on
the export, not the other way round.

**Independent Test**: Export photos taken on two days; check every exported file has the prefix,
numbers follow capture order, and all files of one photo (JPG, RAW, sidecars) share one prefix.

**Acceptance Scenarios**:

1. **Given** a kept photo with a JPG, a RAW and a sidecar, **When** it is exported, **Then** all
   three files get the same prefix and keep their original name after it.
2. **Given** kept photos, **When** they are exported, **Then** the numbers follow capture order
   as one running number for the export folder (four digits, more when needed), not restarting
   on a new day; the date part still changes with the day.
3. **Given** the finish overview, **When** the user looks at a photo row, **Then** it shows the
   final file name with the prefix.
4. **Given** the export, **When** it is done, **Then** the files in the shoot folder (unmarked
   photos) still have their original names; no original is ever renamed in place.
5. **Given** the user does not want a prefix for one export, **When** they switch "Add date and
   number to file names" off in the overview, **Then** files keep their original names (as today).

---

### User Story 4 - Auto-advance skips decided photos (Priority: P2)

With auto-advance on, after Keep or Reject the selection jumps to the next photo that is still
undecided, skipping photos already kept or rejected. Going through a shoot a second time to
handle the leftovers becomes fast.

**Why this priority**: Saves many key presses on the second pass; small change.

**Independent Test**: In a gallery where every second photo is already kept, mark the first
undecided photo; the selection lands on the next undecided photo.

**Acceptance Scenarios**:

1. **Given** auto-advance is on and the next photo is already kept or rejected, **When** the user
   keeps or rejects the current photo, **Then** the selection moves to the next undecided photo in
   the current order (gallery, filter, group or section).
2. **Given** a photo has stars but no Keep or Reject, **When** auto-advance looks for the next
   photo, **Then** that photo counts as undecided.
3. **Given** no undecided photo follows the current one, **When** the user decides it, **Then**
   the selection goes to the first undecided photo before it; if there is none at all, the
   selection stays and a message says "All photos are decided".
4. **Given** the large view, **When** auto-advance moves on, **Then** it shows the next undecided
   photo in the same way.
5. **Given** auto-advance is off, **When** the user decides a photo, **Then** the selection does
   not move (as today).

---

### User Story 5 - Zoom each photo on its own in the comparison (Priority: P3)

In the comparison view the user zooms into one photo to check its focus without the other photos
changing, exactly as in the large view. When they want to compare the same spot in all photos,
they can link the zoom again.

**Why this priority**: The user asked for it; the shared zoom stays useful as an option.

**Independent Test**: Open a comparison with four photos, zoom into one with the wheel or a pinch
and pan it; the other three keep their view.

**Acceptance Scenarios**:

1. **Given** the comparison, **When** the user zooms with the wheel, a pinch or a double-click
   over one photo, **Then** only that photo zooms, at the pointer.
2. **Given** a zoomed photo, **When** the user drags or swipes on it, **Then** only that photo
   pans.
3. **Given** the comparison, **When** the user uses the zoom keys, **Then** the focused photo
   zooms.
4. **Given** the comparison, **When** the user switches "Link zoom" on (key and menu), **Then**
   all photos take the focused photo's zoom and move together again (today's behaviour); switching
   it off lets them move separately again. The choice is remembered.
5. **Given** a photo is replaced in a slot (slide to the next candidate), **When** it appears,
   **Then** it starts at fit.

---

### Edge Cases

- A photo's files changed on disk after the overview was built: that photo is skipped and
  reported, in both the export and the Trash part (as today).
- The export folder is not writable or has no room: the export part cannot be confirmed; the
  overview says why. The Trash part may still run if the user switches the export off.
- One part fails partway (e.g. disk full during the export): the other part still runs; the
  summary lists both results and every photo that was not handled.
- Cancel during the run takes effect between photos; already handled photos stay handled and the
  summary says so.
- The Trash is unavailable on the system: the Trash part behaves as finalize does today.
- A stack (bracket, panorama, multiple exposure): all its kept frames go into the stack's
  sub-folder as today; each frame gets its own number; a closed stack counts as decided only when
  all its frames are decided.
- A photo without a capture date: the prefix uses the file's modification date.
- A group finished while another window or dialog has it open: not possible — finishing is modal.
- Finishing a group that has suggested rejects still open: allowed only when every photo is kept
  or rejected; open suggestions on unmarked photos block it like any unmarked photo.
- Undo after a finish: the finish itself cannot be undone (files were moved); decisions before it
  remain undoable within the remaining photos.
- Comparison with one or two photos left: individual zoom works the same.

## Requirements *(mandatory)*

### Functional Requirements

**Finish step (US1, US2)**

- **FR-001**: The app MUST offer one "Finish" step that replaces the separate Finalize and Export
  steps; its overview MUST show the export part (kept photos), the Trash part (rejected photos)
  and the number of unmarked photos that stay.
- **FR-002**: The Trash part MUST list every file that will be removed, including all files of a
  photo and all frames of affected stacks, with counts and total size (constitution III).
- **FR-003**: The export part MUST show the target folder, every export sub-folder, each photo's
  final file names and counts and size, as the export overview does today.
- **FR-004**: Nothing MUST be moved, renamed or removed before the user confirms the overview once;
  the confirmation MUST cover exactly what the overview showed.
- **FR-005**: The user MUST be able to switch either part off, untick single files and take photos
  out of the Trash set, rename export folders, and change the target folder.
- **FR-006**: Unmarked photos MUST stay in the shoot folder, untouched.
- **FR-007**: The step MUST work when only one part has content (nothing rejected, or nothing
  kept), and MUST say "Nothing to do" when neither part has content.
- **FR-008**: After the run, one summary MUST report exported, trashed, skipped and failed photos,
  with a way to show the export folder.
- **FR-009**: Users MUST be able to finish a single group when every photo of the group is kept or
  rejected; the overview then contains only that group's photos.
- **FR-010**: Finishing a group with undecided photos MUST be unavailable, with a message giving the
  number of undecided photos.
- **FR-011**: After a group is finished, its photos MUST leave the gallery and the culling progress;
  the other groups MUST be unchanged.
- **FR-012**: Both "Finish" and "Finish this group" MUST have keyboard shortcuts and menu entries,
  listed in the shortcut reference and the Quick Start.
- **FR-013**: All safety rules of today's export and finalize MUST remain: no overwrite, files
  checked against the overview before moving, a photo is never split between folders, verified
  copies across volumes, removal to the Trash.

**File name prefix (US3)**

- **FR-014**: Each exported photo's files MUST be named `<YYYY-MM-DD>_<number>_<original name>`;
  all files of one photo share one prefix.
- **FR-015**: The date MUST be the photo's capture date (from its metadata), or the file's
  modification date when there is none.
- **FR-016**: Numbers MUST be one running number for the whole export folder, not restarting per
  day: within one finish they follow capture order; a later finish into the same export folder
  continues after the highest number already used there, so numbers stay unique. At least four
  digits (more when needed).
- **FR-017**: The overview MUST offer "Add date and number to file names" (on by default) and show
  the final names; the choice is remembered.
- **FR-018**: Files in the shoot folder MUST never be renamed.

**Auto-advance (US4)**

- **FR-019**: With auto-advance on, after Keep or Reject the selection MUST move to the next photo
  in the current order that is neither kept nor rejected; stars MUST NOT count as a decision.
- **FR-020**: When no undecided photo follows, the selection MUST go to the first undecided photo
  before it; when none is left, it MUST stay and show "All photos are decided".
- **FR-021**: The same rule MUST apply in the gallery, the group gallery, the large view and the
  "Suggested to remove" section; rating MUST still never advance.

**Comparison zoom (US5)**

- **FR-022**: In the comparison, wheel, pinch, double-click and drag MUST act on the photo under the
  pointer only; zoom keys MUST act on the focused photo.
- **FR-023**: Users MUST be able to switch "Link zoom" on and off with a key and a menu entry; when
  on, all photos follow the focused photo's zoom (today's behaviour). The choice MUST be
  remembered. Default: off.
- **FR-024**: A photo that slides into a slot MUST start at fit (or at the linked zoom when "Link
  zoom" is on).

### Key Entities

- **Finish plan**: what one finish will do — the scope (whole folder or one group), the export
  part (target folder, sub-folders, photos with final file names), the Trash part (photos and
  their files), the unmarked photos that stay, and which parts are switched on.
- **Export name**: a photo's final file name — date, number and original name; shared by all files
  of the photo.
- **Comparison zoom**: per photo slot its own zoom and position, plus the "Link zoom" setting.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A shoot is finished (export and Trash) with one overview and one confirmation,
  instead of two overviews and two confirmations today.
- **SC-002**: A group whose photos are all decided can be finished with one key press plus one
  confirmation.
- **SC-003**: In tests with kept, rejected and unmarked photos, 100 % of kept photos end in the
  export folder with the prefix, 100 % of rejected photos in the Trash, 100 % of unmarked photos
  unchanged in the shoot folder; cancelling changes 0 files.
- **SC-004**: No two exported files in one export folder share a name, over repeated finishes of
  several groups.
- **SC-005**: On a second pass through a shoot where half the photos are decided, reaching each
  undecided photo takes one decision key press (no extra navigation).
- **SC-006**: In the comparison, zooming one photo leaves the others' view unchanged; zoom response
  stays within today's budget for the comparison.
- **SC-007**: The finish overview for 1,000 photos opens within the time the export overview needs
  today.

## Assumptions

- The finish step replaces both Finalize and Export: today's "Finalize" key opens the finish
  overview, today's "Export" key opens it too, scrolled to the export part (keys are settled in
  the plan's shortcut contract). The "Finish culling" path of feature 008 (nothing rejected →
  offer the export) is absorbed by the combined step.
- Kept photos are **moved** to the export folder, as today; nothing is copied.
- Order of the run: export first, then Trash; a failure in one part does not stop the other.
- The prefix is applied only to exported files; the existing folder and clash rules (group
  folders, `Singles`, stack sub-folders, ` (n)` on clashes) stay.
- "Decided" means kept or rejected. A closed stack counts as decided when all its frames are.
- "Suggest weaker duplicates in this group" (feature 006) now compares the **whole group** with its
  sharpest photo, not only frames of a burst seconds apart (user request after the walkthrough).
  The setting for every group keeps the burst rule.
- Settings are grouped in pages (General, View, Comparison, Finish, Suggestions, AI and people)
  and hold every switch and default, applied at once (user request after the walkthrough).
- "Link zoom" on is the default: after the walkthrough the user asked to keep zooming all photos
  together; per-photo zoom is one key (`L`) away and the choice is remembered.
- A finish cannot be undone; this is stated in the overview (as for finalize today).
- Constitution III: the per-group finish is a separate, explicit finalize step for that group,
  with the full overview and confirmation; it runs only on decided photos.
