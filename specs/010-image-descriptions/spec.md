# Feature Specification: Image Descriptions

**Feature Branch**: `010-image-descriptions`

**Created**: 2026-12-10

**Status**: Draft

**Input**: User description: "please implement the image-to-text embedings for image descriptions."

## Clarifications

### Session 2026-12-10

- Q: Should the description be keywords from a built-in vocabulary or a generated sentence? → A: A
  generated sentence ("Two people walking on a beach at sunset"), from its own captioning model
  next to the image-and-text model.
- Q: Should the models be bundled with LAICA or downloaded on request? → A: Bundled, like the face
  and subject models; LAICA works offline from the first start.
- Q: Which search languages? → A: English only.

## Overview

Feature 007 taught LAICA to find the main subject and to name everyday objects from a fixed list
("dog", "person", "bicycle"). It left out the larger step: an image-and-text model that places
photos and words in the same space, so that LAICA can tell how well **any** words describe a photo
(feature 007 spec, "Free-text search … may come later"; feature 003 research, "content-based
names … deferred").

With such a model LAICA can, on the user's own computer:

1. **Describe** each photo in one short sentence ("Two people walking on a beach at sunset"),
   from a captioning model that runs next to the image-and-text model.
2. **Find** photos by free text ("bride laughing", "red car at night", "dog jumping into water").
3. **Name** photo groups by what they show ("Beach at sunset") instead of only by date and time.
4. **Find similar** photos to the one selected, across the whole folder.

Constitution: everything runs locally and offline (Principle I); descriptions and matches are
suggestions that never decide anything (Principle II); the analysis runs in the background without
slowing culling (Principle IV) and works on the CPU, faster with a graphics card (Principle V);
a stack is described once, as a whole (Principle VI); every action has a key (Principle VII).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Find photos by describing them (Priority: P1)

After a wedding the photographer needs "the first dance", "the rings", "the cake" for a client
request. They press the find key, type "rings", and the gallery shows the photos that match best,
best match first. They refine to "rings on hands", pick, and go back to all photos with one key.

**Why this priority**: it is the most direct value of an image-and-text model and works without
any other part of this feature; finding a moment in 2,000 photos by scrolling costs minutes.

**Independent Test**: open a folder with known content, search for a word that describes a few
photos, check that those photos come first and unrelated photos are not shown.

**Acceptance Scenarios**:

1. **Given** a folder whose photos are analysed, **When** the user searches for "dog", **Then**
   the gallery shows only the photos that match well enough, best match first, with the number of
   matches.
2. **Given** a search is active, **When** the user clears it (key or button), **Then** all photos
   are shown again, in their usual order, with the selection kept.
3. **Given** the analysis is still running, **When** the user searches, **Then** the results show
   the analysed photos and say how many are not analysed yet; the results grow as analysis
   continues.
4. **Given** a search with no good match, **When** it is run, **Then** LAICA says "No photos match
   …" instead of showing poor matches.
5. **Given** a search is active, **When** the user keeps, rejects or rates photos, **Then** these
   work as usual and the search stays active.

---

### User Story 2 - A short description of each photo (Priority: P2)

While culling the photographer sees in the sidebar what LAICA understood in a photo — "Two people
walking on a beach at sunset". A wrong description is easy to spot and has no effect on any
decision.

**Why this priority**: it makes the model's view visible (trust), helps when photos are similar,
and feeds the group names (US3); but culling works without it.

**Independent Test**: select analysed photos of known content and check that the sidebar shows a
short description that fits.

**Acceptance Scenarios**:

1. **Given** an analysed photo, **When** it is selected, **Then** the sidebar shows its description
   as one short English sentence, marked as LAICA's suggestion.
2. **Given** a description, **When** the user clicks a word of it (or uses the key "search for this
   description"), **Then** a search for that word (or the whole sentence) starts (US1).
3. **Given** a photo is selected whose description is not ready, **When** the background work is
   busy elsewhere, **Then** that photo's description is prepared next.
4. **Given** a photo not analysed yet, **When** it is selected, **Then** the sidebar says the
   description is still being prepared, without delaying the photo.

---

### User Story 3 - Group names that say what the group shows (Priority: P2)

Groups today are named by date and time ("2026-06-01 09-00 Series 2"). With descriptions, LAICA
suggests a name from the content of the group ("Beach at sunset", "Cake cutting"). The user can
keep it, rename it as today, or switch content names off.

**Why this priority**: the deferred part of feature 003's names; it makes the group gallery and
the export folders (Finish, feature 009) easier to read.

**Independent Test**: open a folder with groups of distinct content and check that the suggested
names fit the content and that user-given names never change.

**Acceptance Scenarios**:

1. **Given** a group whose photos are analysed, **When** the gallery shows it, **Then** its
   suggested name names its content, with the date or time kept as today where needed to tell
   groups apart.
2. **Given** the user renamed a group, **When** descriptions arrive later, **Then** the user's name
   stays.
3. **Given** content names are switched off in the settings, **When** groups are shown, **Then**
   they carry the date and time names as before.

---

### User Story 4 - Find similar photos (Priority: P3)

The photographer likes one frame of a scene and wants to see all other frames of it, even those
that ended up in other groups. They press the "similar" key and the gallery shows the photos most
like the selected one.

**Why this priority**: useful for checking that no better frame is hidden elsewhere; it reuses the
search view of US1.

**Independent Test**: select a photo and check that frames of the same scene come first.

**Acceptance Scenarios**:

1. **Given** an analysed photo is selected, **When** the user asks for similar photos, **Then** the
   gallery shows the photos most similar to it, most similar first, the photo itself first.
2. **Given** that view, **When** the user clears it, **Then** the gallery returns as in US1.

---

### Edge Cases

- A photo whose preview cannot be read: no description, never found by search; it is not counted
  as a problem.
- A stack (bracket, panorama, multiple exposure, closed or open): described once, from its cover
  frame; a search finds the stack, not each frame.
- A JPG+RAW pair is one photo; the description comes from the preview already used for the gallery.
- Search text in another language than English: results may be poor; the search field says that
  searches work in English. Descriptions are in English.
- A very short or very general search ("photo", "image"): treated as no good match rather than
  showing everything.
- The model files are missing or damaged: the feature switches itself off with a note; everything
  else works.
- The feature is switched off: no analysis, no descriptions, no content names; search falls back to
  the object and person search of features 005 and 007.
- A folder moved or reopened: descriptions are reused as long as the photo files are unchanged.
- Filters (marks, stars, people, objects, type) combine with a text search: both apply.

## Requirements *(mandatory)*

### Functional Requirements

**Analysis**

- **FR-001**: LAICA MUST compute, for each photo (each stack once), a representation in a shared
  image-and-text space, on the user's computer, without network access.
- **FR-002**: The analysis MUST run in the background with the other analyses, after the photos
  are browsable, and MUST yield to the large view and to user input (performance budgets of the
  constitution, Principle IV).
- **FR-003**: The analysis MUST work on the CPU alone and SHOULD use the graphics card when the
  existing setting allows it, falling back to the CPU on any problem.
- **FR-004**: Results MUST be stored with the folder's other analysis results and reused until the
  photo file changes.
- **FR-005**: The user MUST be able to switch the feature off in the settings; switched off,
  nothing is analysed and LAICA behaves as before this feature.
- **FR-006**: The models (image-and-text, captioning) MUST be bundled with LAICA, checked for
  integrity like the face and subject models, and work offline from the first start. Their
  licences MUST allow distribution with LAICA and be listed with the others.
- **FR-006a**: The descriptions are generated sentences; the photo representation for search and
  the sentence are computed in the same background step per photo, the selected photo first.

**Search (US1, US4)**

- **FR-007**: The existing find action MUST accept free text; LAICA MUST show the photos that match
  well enough, best match first, and state the number of matches.
- **FR-008**: A search MUST combine with the other filters and MUST be cleared with one key,
  restoring the gallery's order and keeping the selection where possible.
- **FR-009**: While analysis is running, a search MUST show the analysed matches and the number of
  photos not analysed yet, and MUST update as results arrive.
- **FR-010**: Searching 1,000 analysed photos MUST show results in under 1 second.
- **FR-011**: "Similar photos" MUST show the photos most similar to the selected one, using the
  same view as a search.
- **FR-012**: Keep, reject, rate, compare and Finish MUST work unchanged while a search is shown.

**Descriptions (US2)**

- **FR-013**: The sidebar MUST show a description of the selected photo as one short English
  sentence (at most about 20 words), visibly a suggestion and not a user label.
- **FR-014**: Clicking a word of the description MUST start a search for it; a key MUST search for
  the whole description.
- **FR-014a**: Searches are in English; the search field MUST say so.

**Group names (US3)**

- **FR-015**: LAICA MUST suggest a content name for each group whose photos are analysed, of at
  most about four words, keeping date or time where groups would otherwise share a name.
- **FR-016**: User-given group names MUST never be changed; content names MUST be switchable off
  in the settings (on by default).
- **FR-017**: Export folder names (feature 009) MUST follow the shown group names, as today.

**General**

- **FR-018**: Every new action (search, clear search, similar photos) MUST have a keyboard shortcut
  in the registry, shown in the key hints and the shortcut list.
- **FR-019**: Descriptions and matches MUST never set a mark, rating, label or group on their own
  (Principle II).
- **FR-020**: Nothing of this feature may leave the computer: no image, text, description or search
  is sent anywhere.

### Key Entities

- **Photo representation**: per photo (per stack), the photo's place in the image-and-text space,
  with the file signature it was computed from.
- **Description**: per photo, one generated English sentence, with the file signature it was made
  from.
- **Search**: the text (or the photo for "similar"), the matches with their scores, and whether
  results are still growing.
- **Content name**: per group, the suggested name and the descriptions it came from; replaced by
  the user's name when the user renames the group.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: For 20 everyday search terms on the reference set, at least 8 of the first 10 results
  fit the term, judged by the user.
- **SC-002**: Search results for 1,000 analysed photos appear in under 1 second.
- **SC-003**: The background analysis (search representation and sentence) of 1,000 photos finishes
  within 30 minutes on a mid-range laptop without a graphics card (faster with one), and culling
  stays within the existing performance budgets while it runs. The selected photo's description
  appears within 3 seconds when it was not ready.
- **SC-003a**: For at least 8 of 10 photos of the reference set, the user finds the description
  correct (no wrong main content).
- **SC-004**: For at least 8 of 10 groups of the reference set, the user finds the suggested
  content name fitting.
- **SC-005**: A user finds a described moment ("the cake") in a folder of 1,000 photos in under 20
  seconds.
- **SC-006**: With the feature switched off, all existing tests and performance budgets pass
  unchanged.

## Assumptions

- The reference set is `testdata/mixed` plus any samples the user adds to `testdata/`; no private
  folders are used for calibration.
- Two bundled models: an image-and-text model (search, similar photos) and a captioning model
  (sentences, and through them the group names); both as small as the quality allows (constitution
  Principle V favours small, quantised models over marginal accuracy). LAICA grows by a few hundred
  MB.
- Descriptions use the same preview the gallery already decodes; no full RAW processing.
- Search and descriptions are English only; the user interface stays English.
- Analysis order in the background lane: faces → subjects → quality → descriptions, so the
  existing suggestions are not delayed.
- Object search from feature 007 keeps working; free text adds to it rather than replacing it.
- Content names are suggestions in the same sense as today's date-and-time names.
