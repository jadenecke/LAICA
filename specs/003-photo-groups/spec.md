# Feature Specification: Photo Groups, Best-of-Group Comparison and Grouped Export

**Feature Branch**: `003-photo-groups`

**Created**: 2026-11-30

**Status**: Draft

**Input**: User description: "I would like to group picture by some feature, i.e. day or time, and/or the same motive, i.e. when i take a series of images which are fairly similir because its high burst images or similar motive from a different angle or the same bird or things like that. It should enable me to more easily decide on which picture is the best from a series of images. Because this grouping is slightly subjective, please err on the side of more groups, rather than throwing together unrelated things. Also display them in a way that the groups are only slightly visually differentiated in the gallery view. Provide a feature where i can merge or split groups, and that i can drag&drop pictures from one group to another. Also provide a feature where i once i selected a couple of pictures from one group, i.e. by stars, such that i can then make a final choice, i.e. a 2x2 grid wich is slideable to select the best pictures and once one picture is removed, it updates the grid and only shows the remaining ones. This also ties into the Output file format where there should be one output folder which contains one folder per image group. Make suggested names based one the grouped content and which are easily editable by the user. If the content based named suggestion is to difficult for the current step, we can also use dummy names and defeer this suggested names feature to a later revision."

## Overview

Photographers shoot in series: a burst of a bird taking off, ten frames of the same portrait, a
landscape from three angles. Today LAICA shows every photo of a folder as one long, flat gallery,
so picking the best frame of a series means remembering which neighbours belong together.

This feature adds **groups**: LAICA suggests which photos belong to the same series (taken close
together in time and showing the same subject), shows them as subtly separated runs in the
gallery, lets the user correct the suggestion (merge, split, move photos between groups), offers a
**comparison grid** to narrow a group's candidates down to the best photos, and **exports** the
result into one output folder with one sub-folder per group, named with an editable suggestion.

Terms used in this spec:

- **Group**: a set of photos (items, i.e. JPG+RAW pairs count as one) that belong to the same
  series. Every photo belongs to exactly one group; a photo that matches nothing forms a group of
  one ("single").
- **Day**: the calendar day of capture. Groups never span two days.
- **Suggested grouping**: the grouping LAICA proposes. It is only a suggestion (constitution
  Principle II) until the user changes it; it never changes a mark, rating or file.
- **Candidates**: the photos of one group the user wants to compare in the end, e.g. those with at
  least a chosen star rating.

## Clarifications

### Session 2026-11-30

- Q: What does removing a photo from the comparison grid do to it? → A: It is marked **reject**
  (reversible; its files only leave the folder in Finalize).
- Q: Which photos does the export contain, and are they copied or moved? → A: **Kept photos are
  moved** (with overview and confirmation). Before exporting, the user is **warned if photos are
  still unmarked** (not kept, not rejected). The gallery must also offer filters for kept,
  rejected, unmarked, unrated and by stars, so those photos are easy to find.
- Q: Where do groups with only one photo go in the export? → A: All singles go into **one shared
  "Singles" sub-folder**.
- Q: When leaving the comparison grid, what happens to the remaining photos and the rest of the
  group? → A: Finishing with **Enter** marks the remaining candidates **kept**; leaving with **Esc**
  changes nothing. Group photos that were not candidates are never touched.
- Q: Does a group with several photos but only one kept photo get its own export folder? → A: Yes;
  the folder rule counts the group's members, not its kept photos. Only groups of exactly one
  photo go into "Singles".
- Q: Which photos form the reference set for judging grouping quality (SC-001)? → A: The synthetic
  sample folder for automated tests, plus 1–2 of the user's real shoots, labelled by the user
  (grouped by hand in LAICA), as the acceptance check on which thresholds are tuned.
- Q: When the target already has a sub-folder of the same name (e.g. from an earlier export), add
  to it or create a numbered one? → A: **Add to the existing folder**; clashing files get a
  numbered name, nothing is overwritten, and the overview says "adds to existing folder".

### Revision 2026-11-30 (after the first implementation)

- User request: "make the groups such that each group has its own row … do the group mode similar
  to the gallery mode with the zooming and regridding based on space, so the workflow would be:
  overall gallery mode: fix groups, group gallery: select best photo from each group. Allow to
  reject whole group, and add a hotkey / button to mark all unmarked images in the group as
  rejected. Also add a small info window at the bottom left which shows relevant hotkeys to the
  current situation." → User Story 7, FR-042–FR-047.
- User request (2026-12-01): "make the grouping bands slightly more apparent and add the group
  name to the top of the band … show the currently selected group in a slightly more prominent
  highlight color" → FR-007 refined: bands ~4–6 % lighter than the background, the group's name
  on a thin strip at the top of its band (with the date on a day's first group), and the band of
  the selected photo's group in a bluish highlight with a bold name.
- Follow-up (2026-12-01): the name must not be cut off at one photo but run across the group's
  photos; slightly larger font; band only as high as the name needs above the photos (cells follow
  the photos' shape); a slightly bigger horizontal gap at group boundaries.
- Follow-up (2026-12-01): rows justified like block text (gaps at group boundaries have a minimum
  and grow to fill the line); group names that looked wrong after scrolling fixed; an option to
  clear the current folder's culling progress (marks, ratings, groups, analysis, export log,
  cached thumbnails); an option to reset all settings to defaults; user-defined keyboard
  shortcuts (Help ▸ Keyboard Shortcuts).
- Follow-up (2026-12-02): dragging a group by its name (band title or group-gallery header) onto
  another group merges them, while dragging photos still moves single photos; a renamed group
  name is kept when the name field is left in any way (click elsewhere, Tab, …), not only with
  Enter; Esc still cancels.
- Follow-up (2026-12-02): the group name is edited in the gallery itself, in a field over the
  group's name (band title or group-gallery header), not in the sidebar; the sidebar only shows
  the name.
- Follow-up (2026-12-02): a right-click menu in the gallery; "merge the groups of the selected
  photos" (J) and "new group from the selected photos" (Shift+J).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - See my shoot as series instead of a flat list (Priority: P1)

The user opens a folder. Shortly after the thumbnails appear, the gallery arranges the photos into
groups: photos taken in quick succession that show the same subject sit together as one run, and
each new series starts a new run. Days are separated a little more clearly than groups. The
separation between groups is subtle (for example a slightly larger gap and a faint alternating
background), so the gallery still reads as one calm grid and photos stay the focus. When LAICA is
unsure whether two photos belong together, it keeps them in separate groups.

**Why this priority**: Everything else (correcting groups, comparing, exporting per group) builds on
groups existing and being visible. On its own it already makes series easy to spot while culling.

**Independent Test**: Open a folder containing three known bursts, a few unrelated single shots and
photos from two days; check that the gallery shows each burst as one group, the singles as
separate groups, nothing from different days in one group, and that keys, marks and ratings work
exactly as before.

**Acceptance Scenarios**:

1. **Given** a folder with a burst of 12 photos of the same bird taken within a few seconds,
   **When** the folder is opened and grouping has finished, **Then** the 12 photos form one group
   and are shown next to each other in capture order.
2. **Given** two consecutive photos taken seconds apart but of clearly different subjects (e.g. a
   bird, then a person), **When** grouping has finished, **Then** they are in different groups.
3. **Given** the same subject photographed again after a long pause (e.g. 20 minutes later),
   **When** grouping has finished, **Then** the later photos form a separate group.
4. **Given** photos taken on two different days, **When** grouping has finished, **Then** no group
   contains photos from both days, and the start of each day is visibly marked with its date.
5. **Given** grouping is still running, **When** the user browses, marks and rates, **Then** all
   actions work normally and the groups appear without moving the current selection away from the
   photo the user is on.
6. **Given** a photo without a readable capture time, **When** grouping runs, **Then** it is grouped
   using its file time and visual content, and is never silently dropped from the gallery.
7. **Given** the groups are shown, **When** the user presses a key to jump to the next or previous
   group, **Then** the selection moves to the first photo of that group.

---

### User Story 2 - Correct the grouping (Priority: P1)

Grouping is subjective, so the user can fix it quickly: merge a group with its neighbour, split a
group in two at the selected photo, and move photos into another group by drag and drop or with
the keyboard. Each correction is immediate, undoable, and remembered when the folder is opened
again.

**Why this priority**: Because LAICA errs towards too many groups, merging must be effortless;
because it can still be wrong, splitting and moving must be too. Without corrections the groups
cannot be trusted for comparison or export.

**Independent Test**: In a grouped folder, merge two groups, split one, drag a photo to another
group, move one with the keyboard, undo the last step, close and reopen the folder; check the
result matches each step and survives reopening.

**Acceptance Scenarios**:

1. **Given** two neighbouring groups, **When** the user merges the selected group with the next
   (or previous) one, **Then** they become one group in capture order and the merged group keeps
   the name of the earlier group unless the user renamed the other one.
2. **Given** a group of 10 photos with the 6th selected, **When** the user splits the group,
   **Then** photos 1–5 and 6–10 form two groups.
3. **Given** several photos selected, **When** the user drags them onto another group (or onto the
   gap between two groups), **Then** they move into that group (or into a new group at that
   place) and every group stays in capture order.
4. **Given** a photo selected, **When** the user uses the keyboard to move it to the previous or
   next group, **Then** it moves there without using the mouse.
5. **Given** any merge, split or move, **When** the user undoes it, **Then** the grouping returns
   to its previous state; redo applies it again.
6. **Given** the user corrected the grouping, **When** the folder is closed and reopened (or new
   photos are added to the folder), **Then** the corrections are kept; only photos the user has not
   placed yet are grouped automatically.
7. **Given** a group emptied by moving all its photos away, **When** the move completes, **Then**
   the empty group disappears.
8. **Given** the user wants to start over, **When** they choose to regroup the folder
   automatically and confirm, **Then** all manual corrections and custom names are discarded and
   a fresh suggestion is shown (undoable).

---

### User Story 3 - Pick the best photos of a group in a comparison grid (Priority: P2)

Within a group the user first rates or marks candidates (e.g. gives 3+ stars to the good frames).
They then open the comparison grid for that group: candidates are shown side by side, four at a
time (2×2). If there are more than four, the user can slide through them. The user removes the
weaker photos one by one; the grid immediately closes the gap and shows only the remaining
candidates, until the best photo(s) remain. The user can look closer at any photo (zoom) while
comparing.

**Why this priority**: This is the core value of grouping — choosing the best frame of a series —
but it needs groups (US1) first and is usable without export (US4).

**Independent Test**: In a group of 8 photos rate 6 with 3 stars, open the comparison for "3+
stars", remove photos until 2 remain; check that the grid always shows only remaining candidates,
that removed photos got the expected decision, and that every step can be undone.

**Acceptance Scenarios**:

1. **Given** a group where 6 photos have at least 3 stars, **When** the user opens the comparison
   for that group with "3 stars or more", **Then** a 2×2 grid shows the first four candidates and
   indicates that 2 more follow.
2. **Given** more than four candidates, **When** the user slides forward or back (keys, wheel or
   swipe), **Then** the grid shows the next or previous candidates without leaving the comparison.
3. **Given** the grid shows four candidates, **When** the user removes one, **Then** it is marked
   rejected, the grid refills immediately with the remaining candidates (the next candidate moves
   up) and the counter updates.
4. **Given** the user removed a photo, **When** they undo, **Then** the photo returns to its place
   in the grid and its previous decision is restored.
5. **Given** two or fewer candidates remain, **When** the grid is shown, **Then** the remaining
   photos are shown larger, filling the space.
6. **Given** the comparison is open, **When** the user zooms into one photo, **Then** the other
   photos zoom to the same relative spot, so details (sharpness, eyes) can be compared directly.
7. **Given** the user selected some photos of a group by hand, **When** they open the comparison,
   **Then** the selection is used as the candidates instead of a star threshold.
8. **Given** candidates remain in the comparison, **When** the user finishes it with Enter,
   **Then** the remaining candidates are marked kept (one undoable step) and the user is back in
   the gallery on the same group with all decisions visible; **When** the user leaves with Esc
   instead, **Then** no further mark is set. Group photos that were not candidates keep their
   decisions in both cases.
9. Every comparison action is available from the keyboard: slide, choose a grid position, remove,
   keep, rate, zoom, finish.

**Removal semantics**: removing a photo from the grid marks it **reject** (as the reject key does:
reversible, undoable, files only leave the folder in Finalize).

---

### User Story 4 - Export the result as one folder per group (Priority: P2)

When culling is done, the user exports the shoot into one output folder. The **kept** photos are
**moved** there: inside the output folder there is one sub-folder per group with two or more
photos (even if only one of them is kept), named after the group, and one shared "Singles" sub-folder for photos that are
alone in their group. Each photo is moved with all files of its stack (JPG, RAW, sidecars).
Before anything is moved, the user sees an overview: target folder, the list of sub-folders with
their names and photo counts, the total size, and a warning if photos are still unmarked. Names
can be edited there as well. File contents are never modified; rejected and unmarked photos stay
in the source folder.

**Why this priority**: The organised output is where the grouping pays off after culling, but
culling and comparison already deliver value without it.

**Independent Test**: Export a culled folder with 5 groups (one of them a single) to an empty
target; check the target contains exactly the expected sub-folders (including "Singles") with the
kept photos' files, byte-identical to before, that names match the edited group names, that
rejected and unmarked photos are still in the source folder, and that a second export to the same
target never overwrites a file silently.

**Acceptance Scenarios**:

1. **Given** a culled folder with groups, **When** the user starts the export, **Then** an overview
   lists every sub-folder that will be created with its name, photo count and size, states that
   the files will be moved out of the source folder, and nothing is moved until the user confirms.
2. **Given** some photos are still unmarked, **When** the overview opens, **Then** it warns how many
   are unmarked (they will not be exported) and offers to go back and show only the unmarked
   photos in the gallery.
3. **Given** the user confirms, **When** the export runs, **Then** every kept photo is moved into
   the sub-folder of its group (or "Singles") with all files of its stack, and progress is shown;
   the user can cancel, and a cancelled or failed export never leaves a photo split between source
   and target or a partially written file.
4. **Given** a group whose kept photos number exactly one (other members rejected or unmarked),
   **When** exporting, **Then** that photo goes into its group's sub-folder only if the group has
   two or more members, i.e. "single" means a group of one photo, not a group with one keeper.
5. **Given** a target folder that already contains a file of the same name, **When** exporting,
   **Then** the existing file is never overwritten silently; the new file gets a unique name (or
   the user chooses otherwise in the overview).
6. **Given** two groups with the same name in one export, **When** exporting, **Then** their
   sub-folders get distinct names (e.g. a numbered suffix) and the overview shows this.
   **Given** the target already contains a sub-folder with a group's name (e.g. from an earlier
   export), **When** exporting, **Then** the group's photos are added to that folder (clashing
   files renamed, none overwritten) and the overview marks it "adds to existing folder".
7. **Given** a group name containing characters not allowed in folder names on some systems,
   **When** exporting, **Then** the folder name is made safe on Windows, macOS and Linux, and the
   overview shows the final name.
8. **Given** the export finished, **When** the user looks at the result, **Then** a summary shows
   the target folder (with a way to open it in the file manager) and the counts per group, and the
   moved photos no longer appear in the source folder's gallery; their marks, ratings and groups
   are kept in the catalog for the exported copy's record.
9. **Given** an export was made, **When** the user undoes decisions afterwards, **Then** undo does
   not move files back; the summary explains this (moving back is done in the file manager).

---

### User Story 6 - Filter the gallery by decision and stars (Priority: P2)

To find what is left to do before exporting, the user filters the gallery to show only kept,
rejected, unmarked, unrated (no stars) photos, or photos with a given number of stars or more.
The filters are reachable by keyboard and by clicking in the sidebar, the active filter is always
visible, and Esc clears it. Groups stay visible around the filtered photos.

**Why this priority**: The export only moves kept photos and warns about unmarked ones; the user
needs a quick way to see exactly those photos. Most mark and star filters exist since feature 001;
this story adds the unrated filter and makes all filters clickable.

**Independent Test**: In a folder with kept, rejected, unmarked, rated and unrated photos, apply
each filter by key and by click; check exactly the matching photos are shown, the sidebar names the
filter, and Esc restores the full gallery.

**Acceptance Scenarios**:

1. **Given** a mix of decisions, **When** the user chooses "kept", "rejected" or "unmarked",
   **Then** only those photos are shown (existing filters, feature 001).
2. **Given** some photos have no stars, **When** the user chooses "unrated", **Then** only photos
   without stars are shown, whatever their mark.
3. **Given** the user chooses "3 stars or more", **Then** only photos with at least 3 stars are
   shown; a mark filter and a star filter can be combined.
4. **Given** the sidebar is shown, **When** the user clicks a filter there, **Then** it applies
   like the keyboard shortcut, and the active filter is highlighted.
5. **Given** a filter is active, **When** the user presses Esc in the gallery or clicks "clear",
   **Then** all photos are shown again.

---

### User Story 7 - Pick the best photo of each group in the group gallery (Priority: P2)

The work has two modes. In the **gallery** the user fixes the groups (merge, split, move, drag).
In the **group gallery** every group starts on its own row below a small header (name, counts,
buttons); a group wraps onto more rows when it does not fit, and the thumbnail size and the
columns follow the window as in the gallery. Here the user picks the best photo(s) of each group:
keep them, then reject the group's remaining unmarked photos with one key (or button) and move on
to the next group; a whole group can be rejected at once. A small panel in the bottom-left corner
shows the keys that matter in the current mode.

**Why this priority**: It turns "choose the best of each series" into a fast, linear pass over the
shoot, building on US1–US3.

**Independent Test**: Switch to the group gallery; every group begins in the first column on a new
row; zooming changes the columns and groups still begin on new rows; keep one photo of a burst,
reject the rest with one key, and the selection moves to the next group; reject a whole group;
undo each in one step; the key panel changes with the mode.

**Acceptance Scenarios**:

1. **Given** the gallery, **When** the user switches to the group gallery, **Then** each group is
   shown as its own block of rows with a header, in capture order; switching back shows the
   flowing gallery again; the mode is remembered.
2. **Given** the group gallery, **When** the user changes the thumbnail size or the window width,
   **Then** the columns adapt and every group still starts on a new row.
3. **Given** a group with one kept photo and several unmarked ones, **When** the user chooses
   "reject unmarked" (key or header button), **Then** exactly the unmarked photos are rejected (one
   undoable step) and, with auto-advance on, the selection moves to the next group.
4. **Given** any group, **When** the user chooses "reject group", **Then** all its photos are
   rejected, including kept ones (one undoable step).
5. **Given** any mode (gallery, group gallery, large view, comparison), **When** the key panel is
   on, **Then** it shows the most relevant keys for that mode in the bottom-left corner; a key
   hides or shows it, and the choice is remembered.

---

### User Story 5 - Name groups (Priority: P3)

Every group has a name, shown discreetly in the gallery at the start of the group and used for its
export sub-folder. LAICA suggests a name; the user can rename a group in place with a single
action and confirm with Enter. In this revision suggestions are built from capture date and time
and the group's position in the day (e.g. "2026-06-14 09-41 Series 3"); names based on what the
photos show (e.g. "Bird take-off") are deferred to a later revision.

**Why this priority**: Names matter mainly for the export; generated names are good enough to
start, and the user can always type a better one.

**Independent Test**: Rename two groups (one via the gallery, one in the export overview), merge a
renamed group with an unnamed one, reopen the folder; check names are kept and used as export
folder names.

**Acceptance Scenarios**:

1. **Given** a new group, **When** it appears, **Then** it has a suggested name derived from its
   capture date and time and its position in the day.
2. **Given** a group, **When** the user starts renaming it (keyboard or double-click on the name),
   types a name and presses Enter, **Then** the new name is shown and kept; Esc cancels.
3. **Given** a renamed group, **When** the folder is reopened or the automatic grouping refines
   other groups, **Then** the user's name is kept.
4. **Given** a group the user has not renamed, **When** it changes (photos added or removed),
   **Then** its suggested name updates to match.

---

### Edge Cases

- **One photo per series** (e.g. landscape walk): every photo is its own group; the gallery must
  still look calm (singles may be shown without extra separation between consecutive singles
  of the same scene type, but each is still its own group for comparison and export).
- **Very long bursts** (hundreds of frames of one subject): stay one group; the comparison grid
  handles hundreds of candidates by sliding.
- **Panning / moving subject**: same subject against a changing background within a burst should
  stay one group; when unsure, split.
- **Similar-looking but unrelated scenes** (two different sunsets on different evenings, two
  different white birds an hour apart): must not be grouped; the time gap separates them.
- **Clock jumps / missing capture times / mixed cameras** (two bodies, one clock wrong): grouping
  must not crash and must not hide photos; mixed-up times may produce more groups, never fewer
  than one per real series is the goal.
- **Sorting by file name** instead of capture time: groups are defined in capture order; when the
  gallery is sorted by name the groups are shown in that order only if it does not break groups,
  otherwise the gallery shows the plain ungrouped view (and says so).
- **Filters** (e.g. "show kept only"): groups stay visible; groups with no visible photo are hidden.
- **Photos added to or removed from the folder** while it is open: new photos join a fitting
  existing group only if the user has not edited that group, otherwise they form new groups; missing
  photos leave their group.
- **Rejected photos**: stay in their group (dimmed as today); export ignores them; Finalize
  continues to work per photo as before.
- **Export target inside the source folder**, on a full disk, or on a read-only location: the
  overview refuses or warns before writing; a failure mid-way reports which groups were exported
  completely.
- **Read-only catalog** (feature 001): grouping is shown but corrections cannot be saved; the user
  is told so.
- **Comparison with one candidate** (or none matching the threshold): the comparison opens with
  that photo shown alone, or explains that no photo matches and suggests lowering the threshold.

## Requirements *(mandatory)*

### Functional Requirements

**Grouping (US1)**

- **FR-001**: The system MUST suggest a grouping of every opened folder automatically, assigning
  every item (JPG+RAW pair = one item) to exactly one group.
- **FR-002**: Groups MUST NOT span two calendar days of capture.
- **FR-003**: Photos MUST only be grouped together when they were taken close together in time
  **and** look alike (same subject/scene); a long pause between photos MUST start a new group even
  if they look alike.
- **FR-004**: When the evidence is ambiguous, the system MUST prefer separate groups over joining
  them (bias towards more, smaller groups).
- **FR-005**: Grouping MUST run in the background, MUST NOT block browsing, marking or rating, and
  MUST NOT move the current selection; a time-based first grouping SHOULD appear first and be
  refined by visual similarity as results become available.
- **FR-006**: Visual similarity MUST be computed entirely on the user's machine, MUST work without
  a GPU, and its results MUST be cached so a reopened folder is grouped again without re-analysis
  of unchanged photos.
- **FR-007**: The gallery MUST show groups as contiguous runs in capture order, with subtle visual
  separation between groups (e.g. a slightly larger gap and/or a faint alternating background)
  and a slightly stronger separation with the date at the start of each day; the separation MUST
  NOT reduce the space given to thumbnails noticeably.
- **FR-008**: Grouping MUST NOT change any mark, rating or file; groups are organisational only.
- **FR-009**: The user MUST be able to jump to the next / previous group by keyboard.
- **FR-010**: The user MUST be able to switch the grouped display off (plain gallery as before)
  and on again; the setting is remembered.

**Correcting groups (US2)**

- **FR-011**: The user MUST be able to merge the current group with the previous or next group.
- **FR-012**: The user MUST be able to split a group into two at the selected photo.
- **FR-013**: The user MUST be able to move one or more selected photos into another group by drag
  and drop, including dropping between groups to create a new group there.
- **FR-014**: Moving selected photos to the previous / next group MUST also be possible by
  keyboard (Principle VII).
- **FR-015**: Every grouping change (merge, split, move, rename, regroup) MUST be undoable and
  redoable together with the existing decision history.
- **FR-016**: Manual grouping changes and names MUST be saved in LAICA's own catalog (never in the
  photo folder) and restored when the folder is reopened; automatic re-grouping MUST NOT override
  them.
- **FR-017**: The user MUST be able to discard all manual changes and regroup automatically, after
  a confirmation.

**Comparison grid (US3)**

- **FR-018**: The user MUST be able to open a comparison for the current group with candidates
  chosen by a minimum star rating, by "kept", or by the current selection.
- **FR-019**: The comparison MUST show up to four candidates at once in a 2×2 grid, with a visible
  counter (e.g. "5–8 of 11"), and MUST let the user slide through further candidates by keyboard,
  mouse wheel and trackpad swipe.
- **FR-020**: Removing a candidate MUST immediately update the grid to show only remaining
  candidates, in their original order, without a gap.
- **FR-021**: With two or fewer candidates remaining, the grid MUST use the available space for
  them (side by side, larger).
- **FR-022**: Zooming one photo in the comparison MUST zoom all shown photos to the same relative
  position and magnification (synchronised zoom).
- **FR-023**: In the comparison, the user MUST be able to keep, reject and rate the focused photo
  and finish the comparison, all by keyboard; every action is undoable. Finishing with Enter MUST
  mark all remaining candidates kept as one undoable step; leaving with Esc MUST NOT change any
  mark; photos of the group that were not candidates MUST NOT be changed either way.
- **FR-024**: Removing a candidate MUST mark it rejected (the same reversible, undoable mark as the
  reject key); no file is touched until Finalize.

**Export (US4)**

- **FR-025**: The user MUST be able to export the folder into a chosen output folder containing one
  sub-folder per group with two or more members, named after the group, plus one shared "Singles"
  sub-folder for photos that form a group of one.
- **FR-026**: Before writing anything, the system MUST show an overview of the target, every
  sub-folder (final name, photo count, size), the total size, and which photos are included;
  nothing is written until the user confirms.
- **FR-027**: All files of a stack (JPG, RAW, sidecars) MUST be exported together into the same
  sub-folder.
- **FR-028**: Export MUST never overwrite an existing file silently; name clashes are resolved by a
  documented, predictable rule (e.g. numbered suffix) shown in the overview. A sub-folder that
  already exists in the target under a group's final name MUST be reused (photos added to it), and
  the overview MUST mark it as existing.
- **FR-029**: Folder names MUST be made valid on Windows, macOS and Linux (forbidden characters,
  reserved names, length, trailing dots/spaces); duplicate group names within one export MUST get
  distinct folders.
- **FR-030**: Export MUST run in the background with progress and cancel; a cancelled or failed
  export MUST leave no partially written file and MUST report what was exported.
- **FR-031**: Export MUST move the kept photos (all files of each stack) out of the source folder,
  and only after the overview has been confirmed explicitly (constitution Principle III); file
  contents MUST NOT be modified, and a moved file MUST be verified complete at the target before
  it is removed from the source.
- **FR-032**: Only kept photos are exported; rejected and unmarked photos stay in the source
  folder. If unmarked photos remain, the overview MUST warn with their count and offer to show them
  (filter "unmarked") instead of exporting.
- **FR-032a**: After an export, moved photos MUST no longer be listed in the source folder's
  gallery; undo of earlier decisions MUST NOT move files back, and the export summary MUST say so.
- **FR-033**: The folder and naming scheme of the export MUST be documented and visible to the
  user (constitution: Image Handling & Output Standards).

**Filters (US6)**

- **FR-039**: The gallery MUST offer filters for kept, rejected, unmarked (existing), unrated
  (no stars, new) and a minimum star rating (existing); a mark filter, the unrated filter and a
  star filter can be combined where meaningful (unrated and a minimum star rating exclude each
  other: choosing one clears the other).
- **FR-040**: Every filter MUST be available by keyboard and by clicking in the sidebar; the active
  filter MUST be highlighted there, and Esc / "clear" removes all filters.
- **FR-041**: While filtering, groups with at least one shown photo stay visible; the others are
  hidden.

**Names (US5)**

- **FR-034**: Every group MUST have a name; new groups get a suggested name built from capture date,
  time and position in the day.
- **FR-035**: The user MUST be able to rename a group in the gallery and in the export overview,
  starting by keyboard or double-click, confirming with Enter and cancelling with Esc.
- **FR-036**: User-given names MUST be kept across reopening, regrouping of other groups, merges
  (the earlier group's name wins unless only the other one was user-named) and splits (the first
  part keeps the name, the second part gets a suggestion).

**Group gallery (US7)**

- **FR-042**: The system MUST offer a group gallery in which every group starts on its own row
  below a header showing its name and kept / rejected / unmarked counts; groups wrap onto further
  rows; switching between gallery and group gallery is one key and is remembered.
- **FR-043**: The group gallery MUST adapt its columns to the window width and the thumbnail size
  (zoom keys, slider, pinch, Mod+wheel) like the gallery, keeping every group on its own rows.
- **FR-044**: Marks, ratings, filters, large view, comparison and undo MUST work in the group
  gallery as in the gallery. Fixing groups (merge, split, move, drag) is done in the gallery.
- **FR-045**: The user MUST be able to reject all unmarked photos of the current group, by key and
  by a header button, as one undoable step; in the group gallery with auto-advance on, the
  selection then moves to the next group.
- **FR-046**: The user MUST be able to reject a whole group (kept photos included), by key and by
  a header button, as one undoable step.
- **FR-047**: A small panel in the bottom-left corner MUST show the keys relevant to the current
  mode (gallery, group gallery, large view, comparison); it never takes focus or clicks, can be
  hidden by key, and the choice is remembered.

**Across the feature**

- **FR-037**: Every new action MUST have a keyboard shortcut registered like all existing actions
  and appear in the shortcut sheet, the searchable shortcut list and the Quick Start where relevant.
- **FR-038**: The sidebar MUST show the current photo's group (name, position "3 of 12", count of
  kept/rejected in the group).

### Key Entities

- **Group**: an ordered set of items of one folder within one day. Attributes: name, whether the
  name was given by the user, whether the group was changed by the user, capture time span,
  members in capture order. Every item belongs to exactly one group.
- **Grouping**: all groups of a folder plus where each came from (suggested vs. user-edited);
  persisted per folder in LAICA's catalog and restored on reopen.
- **Similarity data**: per-item visual description used to decide whether photos look alike;
  cached per item and reused while the file is unchanged. Never leaves the machine.
- **Comparison session**: a group, its candidate list (in order), the window of up to four shown
  candidates, the focused candidate, and the removals made (undoable).
- **Export plan**: target folder, the kept photos with all their files, sub-folder per group (or
  "Singles") with final (safe, unique) name, clash resolutions, total size, and the count of
  photos still unmarked; shown before confirmation.
- **Export result**: per group the files exported, skipped or failed; shown as a summary.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: On the reference set — the synthetic sample folder (automated tests) and 1–2 real
  shoots labelled by the user (acceptance check, used to tune thresholds; photos never leave the
  machine or enter the repository) — at most 2 % of automatically
  formed groups contain photos from two different labelled series (wrongly joined), while at
  least 80 % of labelled series end up as a single group or as consecutive groups that one merge
  per extra piece repairs (bias to splitting, FR-004).
- **SC-002**: For a folder of 1,000 photos on a typical mid-range laptop without a GPU, a first
  time-based grouping is visible within 3 seconds after the metadata pass, and the visually
  refined grouping is complete within 2 minutes, while browsing stays within the existing
  responsiveness budgets (next photo < 100 ms, input acknowledged < 50 ms).
- **SC-003**: Reopening a previously grouped folder of 1,000 photos shows its grouping (including
  corrections) within 1 second after the gallery appears, with no re-analysis of unchanged photos.
- **SC-004**: Merge, split, move and rename each take one action (key or drag) and are reflected in
  the gallery within 100 ms.
- **SC-005**: In the comparison grid, sliding and removing a candidate update the shown photos
  within 100 ms when the candidates' previews are already loaded.
- **SC-006**: A user can choose the best photo of a 10-photo burst using the comparison grid,
  starting from the gallery, in under 1 minute, without using the mouse.
- **SC-007**: An export of 500 kept photos (JPG+RAW) produces exactly one sub-folder per group with
  two or more members plus "Singles", every moved file is present at the target and byte-identical
  to the original, no kept file remains in the source folder, every rejected and unmarked file is
  still in the source folder, and no existing file in the target is overwritten.
- **SC-009**: Each filter (kept, rejected, unmarked, unrated, minimum stars) can be applied in one
  key press or one click and updates the gallery within 100 ms for a folder of 1,000 photos.
- **SC-008**: 100 % of grouping corrections and names survive closing and reopening the folder.

## Assumptions

- Grouping works within one opened folder; grouping across several folders is out of scope.
- "Same motive" is judged from the photos' visual content (overall scene and main subject
  similarity) combined with capture-time proximity; recognising specific individuals (e.g. the
  same bird across the day) is out of scope for this revision — the bias towards more groups
  (FR-004) means such photos stay separate unless the user merges them.
- Default time gaps and similarity thresholds are chosen conservatively from test shoots and may
  later become a user setting; this revision exposes at most a simple "finer / coarser" choice if
  testing shows it is needed.
- Content-based name suggestions (describing what is shown) are deferred to a later revision, as
  the user allowed; this revision suggests date/time-based names (US5).
- Panorama and bracketing detection (constitution Principle VI) are separate, later features; such
  sequences will usually appear as one group here because they are taken quickly and look alike.
- The comparison grid reuses the large view's zoom behaviour (feature 002: wheel, pinch, keys).
- Export writes into a folder the user picks; by default it suggests a new folder next to the
  source folder (e.g. "<folder> — export"), never inside it. When source and target are on the
  same drive the move is a rename; otherwise files are copied, verified and then removed from the
  source.
- Moving files is a file removal from the source folder in the sense of constitution Principle III,
  so it goes through the same confirmation discipline as Finalize; rejected files are still removed
  only by Finalize.
- Existing features keep working unchanged: marks, ratings, filters, Finalize (removal of rejected
  files), undo/redo, the sidebar and all shortcuts of features 001 and 002.
