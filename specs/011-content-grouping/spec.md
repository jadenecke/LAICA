# Feature Specification: Content-Aware Grouping

**Feature Branch**: `011-content-grouping`

**Created**: 2026-12-16

**Status**: Draft

**Input**: User description: "increase the accuracy of the grouping feature with the help of the new
image attributes"

## Overview

LAICA suggests photo groups ("series") from capture time and how alike neighbouring photos look
(feature 003), refined by the main subject and the people and objects in them (feature 007, rule
4b). On the user's two labelled shoots the suggestion still needed 66 corrections for 47 series:
photos of one scene taken from another angle, zoom or exposure look different and are split, and
different scenes shot seconds apart look alike and are joined. Time separated the series far
better than the look did (feature 003 validation).

Feature 010 gave every photo a description: a content vector that says *what* the photo shows,
independent of framing and colour. This feature lets the group suggestions use it: neighbouring
photos that show the same scene stay together even when they look different, and photos that show
clearly different things are separated even when they look alike. Groups stay suggestions; the
user's groups and decisions are never changed.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Same scene, other framing, one group (Priority: P1)

At a wedding the photographer shoots the cake from the front, then zooms in on the topper, then
steps back for a wide frame, within a minute. The look changes from frame to frame (colours,
layout), so today the series is cut into two or three groups that the user must merge. With
content known, LAICA keeps the series together because every frame shows the same scene.

**Why this priority**: Splits are the most frequent correction (most of the 66); each merge costs
the user keystrokes in every shoot.

**Independent Test**: On a labelled shoot whose photos are described, compare the corrections
needed with and without content; the series with changing framing need fewer merges.

**Acceptance Scenarios**:

1. **Given** neighbouring photos taken within two minutes that show the same scene but look
   different (another zoom, angle or exposure), **When** groups are suggested, **Then** they are
   in one group.
2. **Given** a slow change of scene over many frames (a pan from the cake to the guests),
   **When** groups are suggested, **Then** a new group starts once the content no longer matches
   the group's first photo (no chaining).
3. **Given** a photo whose description is missing or failed, **When** groups are suggested,
   **Then** it is grouped exactly as before this feature.

---

### User Story 2 - Different things, separate groups (Priority: P1)

At a market the photographer turns from a stall of red peppers to a red umbrella a few seconds
later. The colours match, so today both may land in one group. With content known, LAICA starts
a new group because the photos show different things, unless they were taken in a tight burst and
also look nearly the same.

**Why this priority**: Wrong joins hide a series inside another and are expensive to find; they
must stay rare (≤ 2 %, feature 003 SC-001).

**Independent Test**: On a labelled shoot, wrongly joined groups with content are no more frequent
than without, and the joins that mix different subjects are fewer.

**Acceptance Scenarios**:

1. **Given** neighbouring photos that look alike but whose content clearly differs, **When**
   groups are suggested, **Then** a new group starts between them, unless they were taken within
   the burst window and look nearly the same.
2. **Given** a burst in which the subject briefly leaves the frame, **When** groups are
   suggested, **Then** the burst stays one group.

---

### User Story 3 - Groups improve while descriptions arrive (Priority: P2)

The user opens a large folder. Groups appear at once from time and look; the descriptions arrive
over the next minutes, and each day's groups are refined once all its photos are described. The
user keeps working throughout.

**Why this priority**: Descriptions are the slowest analysis; the user must not wait for them and
must not lose their place.

**Independent Test**: Open a folder without stored descriptions, keep culling, and check that
groups are refined day by day, that edited groups never change, and that the view stays on the
selected photo.

**Acceptance Scenarios**:

1. **Given** some photos of a day are not yet described, **When** groups are suggested, **Then**
   that day is grouped as before this feature.
2. **Given** the last photo of a day is described, **When** groups are suggested again, **Then**
   the day's suggested groups may change; the selected photo stays selected and visible.
3. **Given** groups the user created, renamed, merged, split or moved photos into, **When**
   descriptions arrive, **Then** those groups are not changed.
4. **Given** descriptions are switched off or their models are missing, **When** groups are
   suggested, **Then** grouping is exactly as before this feature.

### Edge Cases

- Unreadable photo (no vector): it counts as analysed for the day; between it and its neighbours
  only the rules before this feature apply.
- Stacks (feature 004): the stack's cover stands for it, as for the look; no group boundary falls
  inside a stack.
- Different days are never joined; a gap above the hard gap still always splits.
- Content agrees but the look differs completely (e.g. a black frame between two scene photos):
  the photo must still resemble the group's first photo a little (the existing anchor check).
- Subjects (rule 4b) and content disagree: a clear change found by either splits (subject to the
  tight-burst exception); a join needs no clear change from either.
- Content names (feature 010) follow the new groups; user-given names never change.
- Folders opened before this feature: a day's stored suggestion is kept until all its photos are
  described, then recomputed with content (refined days are recomputed on every open anyway).

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: When all photos of a day (outside user groups) have a description or are known to
  have none, LAICA MUST use content similarity of neighbouring photos when suggesting that day's
  groups; otherwise the day MUST be grouped as before this feature.
- **FR-002**: Neighbouring photos within the hard gap whose content clearly matches, and whose
  content still matches the group's first photo, MUST be joined even if their look similarity is
  below the existing bar; the existing anchor check on the look MUST still apply.
- **FR-003**: Neighbouring photos whose content clearly differs MUST NOT be joined, except within
  the burst window when their look is nearly the same.
- **FR-004**: The content signal MUST combine with the subject signal (feature 007): a clear change
  from either splits; joins follow FR-002 and rule 4b.
- **FR-005**: Groups the user edited, decisions, ratings and files MUST never be changed (feature
  003 rule 5, constitution II).
- **FR-006**: The same inputs MUST give the same groups (deterministic, ties by file name).
- **FR-007**: The thresholds MUST be calibrated on labelled shoots with the grouping report and
  recorded with the results; the report MUST compare the suggestion with and without content.
- **FR-008**: Grouping MUST use the stored descriptions only; it MUST NOT describe photos itself
  or slow the browsing (computing a day's suggestion stays off the interface thread).
- **FR-009**: With descriptions off or unavailable, grouping MUST be identical to version 4
  (feature 007).
- **FR-010**: Refined groups MUST keep the user's place in the gallery (the selected photo stays
  selected and visible), as for feature 007.

### Key Entities

- **Content similarity**: how alike two photos are in what they show, from their stored
  descriptions (feature 010); symmetric, 1 for the same photo.
- **Grouping thresholds**: the existing set (feature 003, 007) plus the content bars: "same
  content", "content anchor", "clear change".

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: On the labelled shoots (at least private shoot C), the suggestion with content needs at least 25 % fewer
  corrections than without (version 4), measured by the grouping report.
- **SC-002**: Wrongly joined groups stay at or below 2 %, and series kept whole or repairable by
  merges stay at or above 87 % (the version 2 result).
- **SC-003**: Recomputing a day's groups with content for 1,000 photos takes under 0.5 s off the
  interface thread; browsing budgets (feature 001–010) are unchanged.
- **SC-004**: With descriptions off, the suggestion for every test shoot is identical to
  version 4.

## Assumptions

- The descriptions (feature 010) are the "new image attributes"; people and objects already feed
  grouping through rule 4b and are not changed here.
- Only the content vector is used, not the caption text (the caption is a lossy summary of the
  same vector content and varies in wording).
- Calibration uses a private shoot the user grouped by hand ("private shoot C", about 1,000
  photos; its groups are in LAICA's catalog). Nothing identifying it (path, name, file names,
  subject) is committed; only counts and metrics. The two labelled shoots of feature 003 can be
  checked by the user with the same report. `testdata/mixed` is a regression check (few series).
  Two shoots of another style followed ("private shoots D and E"); the thresholds were
  re-checked on all three (research C8).
- No new setting: the content signal follows "Describe photos" (feature 010), as subjects follow
  their switch (feature 007).
- Feature 010's rule that descriptions never set a group (010 FR-019) is narrowed here: they
  shape *suggested* groups, which the user confirms or corrects; they never touch user groups.
