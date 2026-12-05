# Feature Specification: Cleanup and Polish

**Feature Branch**: `008-cleanup-polish`

**Created**: 2026-12-05

**Status**: Draft

**Input**: User description: "Cleanup and polishing, and some minor fixes of the current app state."

## Overview

Features 001–007 are implemented. Before new features, LAICA's current state is tidied up.

- **Minor fixes.** Small defects found while building 005–007 are fixed. These include the
  unreliable test, the histogram's hidden grid lines, and the first slow steps in the large view
  after a folder opens.
- **Polish.** Everything the user reads matches what the app does: README, help, Quick Start,
  About, settings texts and messages.
- **Cleanup.** The program is easier to maintain:
  - the very large main window is split into focused parts;
  - the whole app passes the same type checks as its core;
  - leftovers from earlier features are removed (old branches, temporary code paths, outdated
    notes).

No new user-facing feature is added. Every change keeps the constitution's guarantees (local
only, suggest never decide, no silent deletion, fast, keyboard-first). The 007 calibration (T045)
and the hand walkthroughs of the earlier features stay separate. They depend on the user's sample
photos.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Small defects are fixed (Priority: P1)

The photographer uses LAICA daily. Small annoyances found during features 005–007 are gone:

- the histogram shows its grid lines again;
- the first photos in the large view at 100 % right after opening a folder appear as quickly as
  later ones;
- the minor issues the user reports are fixed
  [NEEDS CLARIFICATION: which minor fixes does the user have in mind beyond the ones LAICA's own
  checks found?].

**Why this priority**: Fixes are what the user notices directly.

**Independent Test**: Each fix has a test or a measured budget that failed before and passes after.

**Acceptance Scenarios**:

1. **Given** a photo with a histogram, **When** it is shown in the sidebar, **Then** the quarter
   lines are visible over the coloured areas.
2. **Given** a folder was just opened, **When** the user goes to the next photo at 100 % zoom,
   **Then** the steps right after opening stay within the large-view budget, like later steps.
3. **Given** the full automated test suite, **When** it runs ten times in a row, **Then** it gives
   the same result every time (no test that sometimes fails).

---

### User Story 2 - What the user reads is correct and consistent (Priority: P1)

A new user reads the README, the Quick Start and the About box. They describe all features
LAICA has (including suggested rejects, subjects and objects, the GPU option and the background
work in the status bar) in the same words the app uses. They describe no feature that was
dropped.

**Why this priority**: Outdated texts mislead users and cost support time.

**Independent Test**: Review README, Quick Start, About, settings and menu texts against the
feature list. Automated checks confirm every shortcut and action named in the texts exists.

**Acceptance Scenarios**:

1. **Given** the README, **When** compared with features 001–007, **Then** each feature is
   described and nothing that does not exist is promised.
2. **Given** the Quick Start, **When** it names an action, **Then** the action exists with that key
   and that name.
3. **Given** two places naming the same thing (menu, shortcut list, help, settings, status bar),
   **When** compared, **Then** they use the same term.

---

### User Story 3 - The program is easier to maintain (Priority: P2)

The developer can find and change behaviour without reading thousands of lines. The checks cover
the whole program, and the repository holds no leftovers.

**Why this priority**: It keeps future features fast to build and reduces regressions, but users
do not see it directly.

**Independent Test**: Structure and checks are verifiable: file sizes, type checks over the whole
app, the list of branches, and a test suite that passes unchanged.

**Acceptance Scenarios**:

1. **Given** the main window, **When** the cleanup is done, **Then** its responsibilities (folder
   loading, grouping, large view, people, suggestions, subjects, status) live in focused parts. No
   single part is more than about 1,500 lines, and behaviour is unchanged (all tests pass without
   edits to their expectations).
2. **Given** the type checks, **When** they run over the whole program, **Then** they report no
   errors (today only the core is checked; the rest has 100 findings).
3. **Given** the repository, **When** listed, **Then** merged feature branches, dead code paths
   and outdated notes are gone. Temporary calibration code is removed or clearly kept on purpose
   [NEEDS CLARIFICATION: should the temporary "store all faces as examples" setting from feature
   005 be removed now, or kept until the app is finalized as planned?].

---

### User Story 4 - Speed budgets give a reliable picture (Priority: P2)

The developer runs the speed budgets and gets a clear, repeatable answer. Every budget either
passes, or is listed as a known, accepted exception with its reason.

**Why this priority**: Budgets that fail for known reasons hide new regressions.

**Independent Test**: Run the budget suite three times; the results are the same pass / fail set.

**Acceptance Scenarios**:

1. **Given** the budget suite with the background analysis switched off, **When** it runs,
   **Then** every budget passes.
2. **Given** the budget suite with the subject analysis running, **When** it runs, **Then** the
   results are recorded. Any budget still over its limit is listed with its reason and accepted.

---

### Edge Cases

- **Behaviour must not change by accident**: splitting the main window must not change keys,
  menus, undo history or saved settings; the full test suite and the shortcut contract guard it.
- **Old catalogs and settings**: a catalog or preference written by an earlier version still
  opens unchanged (no schema change in this feature).
- **Removing the temporary face setting** (if chosen): stored examples beyond the ones used for
  recognition are not needed by any feature. Removing them must never delete a person or a
  confirmed name.
- **Branches**: only branches already merged into main are removed; nothing is pushed.
- **Platform**: polish must not break Windows / Linux paths that cannot be tested here; such
  changes are kept minimal.

## Requirements *(mandatory)*

### Functional Requirements

**Fixes**

- **FR-001**: The sidebar histogram MUST show its quarter lines over the coloured areas, as before
  the speed-up.
- **FR-002**: Going to the next photo in the large view (fit and 100 %) MUST stay within the
  constitution's budget also in the first steps after a folder opens, when its neighbours were
  prefetched.
- **FR-003**: The automated test suite MUST give the same result on repeated runs; tests that
  sometimes fail MUST be made reliable (not removed).
- **FR-004**: The minor fixes the user lists MUST be fixed, each with a test where practical.

**Polish**

- **FR-005**: README, Quick Start, About, settings texts, menu and shortcut names MUST describe
  features 001–007 as they are, with consistent terms; an automated check MUST confirm that every
  key and action named in the help exists.
- **FR-006**: Messages and labels MUST use one term per concept across the app (e.g. "Suggested
  to remove", "subject", "background work").

**Cleanup**

- **FR-007**: The main window's responsibilities MUST be split into focused parts, with no change
  in behaviour, keys, menus, undo or stored data.
- **FR-008**: The whole program MUST pass the type checks and lint rules that today apply to its
  core.
- **FR-009**: Merged feature branches, dead code, unused helpers and outdated notes MUST be
  removed; the project notes (CLAUDE.md) MUST describe the resulting structure.
- **FR-010**: Temporary calibration code MUST be handled per the user's decision (see User Story 3).

**Speed budgets**

- **FR-011**: The speed budget suite MUST give repeatable results; budgets that cannot be met
  MUST be documented as accepted exceptions with their reason.

### Key Entities

None new. Existing data (catalog, people data, preferences) is unchanged; no schema change.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: The full automated test suite passes 10 runs in a row without a single failure.
- **SC-002**: All speed budgets pass with the background analysis off; with it on, every
  remaining exception is listed with its reason.
- **SC-003**: The type checks report 0 findings over the whole program (from 100 today).
- **SC-004**: No source file of the window is longer than about 1,500 lines (from 4,538 today).
- **SC-005**: Every feature of 001–007 is described in the README and the Quick Start; a reader
  finds no description of something LAICA does not do.
- **SC-006**: No user-visible behaviour changes except the listed fixes: the shortcut contract and
  all existing tests pass without changing what they expect.

## Assumptions

- The cleanup works on the current main (features 001–007 merged).
- No new dependencies, models or catalog schema changes.
- Hand walkthroughs and calibrations that need the user's photos stay in their features' task
  lists (005 T050 / T051, 006 T057 / T058, 007 T045); they are not part of this feature.
- Windows and Linux are not available for testing here; platform code is only touched where
  needed.
- LAICA's own licence decision and packaging are separate, later work.
