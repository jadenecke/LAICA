# Feature Specification: Cleanup and Polish

**Feature Branch**: `008-cleanup-polish`

**Created**: 2026-12-05

**Status**: Draft

**Input**: User description: "Cleanup and polishing, and some minor fixes of the current app state."

## Clarifications

### Session 2026-12-05

- Q: Which minor fixes beyond the ones LAICA's checks found? → A: Both. The user adds: (1) finishing
  the culling must be possible when no photo is rejected (today the confirm button is greyed out
  and only Cancel works); (2) folder-wide view information — view mode, thumbnail size and the
  active filters — moves from the sidebar into the bottom status bar.
- Q: Remove the temporary "store all faces as examples" setting now? → A: No; keep it until the
  app is finalized (the reminder stays).
- Q: What should "Finish culling" do when no photo is rejected? → A: Close the overview with
  "Culling finished — nothing removed", then offer "Export the kept photos now?" (Yes opens the
  Export overview). No new "finished" state is stored.

## Overview

Features 001–007 are implemented. Before new features, LAICA's current state is tidied up.

- **Minor fixes.** Small defects are fixed:
  - finishing the culling when nothing is rejected;
  - the unreliable test;
  - the histogram's hidden grid lines;
  - the first slow steps in the large view after a folder opens.
- **Status bar.** Folder-wide view information (view mode, thumbnail size, active filters) moves
  from the sidebar into the bottom status bar, next to the folder, the culling progress and the
  background work. The sidebar keeps what is about the current photo.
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

- when every photo is kept and none is rejected, the culling can still be finished (today the
  confirm button is greyed out and only Cancel works);
- the histogram shows its grid lines again;
- the first photos in the large view at 100 % right after opening a folder appear as quickly as
  later ones.

**Why this priority**: Fixes are what the user notices directly.

**Independent Test**: Each fix has a test or a measured budget that failed before and passes after.

**Acceptance Scenarios**:

1. **Given** a folder where no photo is rejected, **When** the user opens Finalize, **Then** it says
   that nothing will be removed and offers **Finish culling** (enabled, same key as the confirm
   action). Confirming closes the overview with "Culling finished — nothing removed", touches no
   file, and asks "Export the kept photos now?". Yes opens the Export overview; No returns to the
   gallery. Cancel still just closes.
2. **Given** rejected photos exist, **When** Finalize opens, **Then** it behaves as today (move to
   Trash after confirmation).
3. **Given** a photo with a histogram, **When** it is shown in the sidebar, **Then** the quarter
   lines are visible over the coloured areas.
4. **Given** a folder was just opened, **When** the user goes to the next photo at 100 % zoom,
   **Then** the steps right after opening stay within the large-view budget, like later steps.
5. **Given** the full automated test suite, **When** it runs ten times in a row, **Then** it gives
   the same result every time (no test that sometimes fails).

---

### User Story 1b - Folder-wide information in the status bar (Priority: P1)

The photographer wants the sidebar to be about the current photo. What is about the whole view
moves to the bottom status bar, in the same compact style as the folder, the progress and the
background work:

- the view (gallery, groups, large view with its zoom, comparison);
- the thumbnail size;
- the active filters.

Each item shows a short symbol or text. A click (or its key) opens a small box with details and
controls: thumbnail size slider; filter toggles; view switches.

**Why this priority**: Asked for by the user; it frees the sidebar for photo information.

**Independent Test**: With filters set and a thumbnail size changed, the status bar shows both. A
click opens their boxes and changes take effect. The sidebar no longer has the Filter and View
sections.

**Acceptance Scenarios**:

1. **Given** the gallery, **When** the user looks at the status bar, **Then** it shows the view
   mode and the thumbnail size; in the large view it shows the zoom.
2. **Given** active filters (marks, rating, type, person / object, suggested), **When** shown,
   **Then** the status bar shows them as one compact item ("Filter: ✕ ≥ 3★ · dog"). A click opens a
   box listing them with toggles, and clearing them works there and with the existing key.
3. **Given** no filter is active, **When** shown, **Then** the filter item is quiet or hidden; the
   box can still be opened by its key to set one.
4. **Given** the sidebar, **When** shown, **Then** it contains only photo-specific sections
   (group, people, type and subjects, histogram, photo info). All existing filter and view keys
   keep working.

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
   and outdated notes are gone. The temporary "store all faces as examples" setting of feature 005
   is **kept** on purpose until the app is finalized (clarification), marked as such in the code
   and notes.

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
- **Finishing with nothing to remove**: it must never move or remove any file, and it must
  still ask for the explicit confirmation like a removal does (constitution III). With open
  suggestions, the overview still says how many suggestions are undecided.
- **Sidebar layout saved by an earlier version**: stored section heights of sections that moved
  to the status bar are ignored; nothing breaks.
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
- **FR-004**: When no photo is rejected, Finalize MUST offer **Finish culling** (enabled, with the
  confirm key). Confirming touches no file, shows "Culling finished — nothing removed", and then
  offers to export the kept photos (Yes opens the Export overview, with its own confirmation; No
  returns). No "finished" state is stored. With rejected photos, Finalize behaves as today.
- **FR-004a**: The bottom status bar MUST show the view (mode; zoom in the large view), the
  thumbnail size and the active filters as compact items. Each MUST have a detail box with its
  controls, opened by a click or a key. The sidebar's Filter and View sections MUST move there;
  existing filter and view keys MUST keep working.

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
- **FR-010**: The temporary "store all faces as examples" setting MUST be kept, and marked in code and
  notes as temporary until the app's finalization (reminder kept).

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
- **SC-006**: No user-visible behaviour changes except the listed fixes and the moved status-bar
  items. The shortcut contract and all other existing tests pass without changing what they expect.
- **SC-007**: A folder with nothing rejected can be finished in one confirmation (two key presses
  from the gallery), and the export of its kept photos is one more answer away.

## Assumptions

- The cleanup works on the current main (features 001–007 merged).
- No new dependencies, models or catalog schema changes.
- Hand walkthroughs and calibrations that need the user's photos stay in their features' task
  lists (005 T050 / T051, 006 T057 / T058, 007 T045); they are not part of this feature.
- Windows and Linux are not available for testing here; platform code is only touched where
  needed.
- LAICA's own licence decision and packaging are separate, later work.
