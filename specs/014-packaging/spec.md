# Feature Specification: Packaging (macOS, first step)

**Feature Branch**: `014-packaging`

**Created**: 2026-12-18

**Status**: Draft

**Input**: User request: "start the packaging feature with your suggestion" — PyInstaller, macOS
only, unsigned, the large description models downloaded on first start, a GitHub Actions job that
builds it.

## Overview

LAICA runs only from its source folder today (Python, a virtual environment, the code). This
feature makes an installable macOS app: `LAICA.app` in a disk image (`.dmg`) that contains its own
Python and every library, starts with a double-click, and uses the same per-user data and cache
folders as the source version. The large description models (CLIP, Florence-2) are not inside;
the app offers to download them on first start as the source version does. Windows, Linux, code
signing and notarisation follow later.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Install and start LAICA on a Mac (Priority: P1)

A photographer downloads `LAICA-<version>-macOS-arm64.dmg`, drags LAICA into Applications, opens
it (the first time with right-click ▸ Open, since the app is not signed), and culls a folder:
gallery, large view, decisions, groups, faces, suggestions and Finish all work.

**Why this priority**: The point of packaging.

**Independent Test**: Build the app, run its self-check, open it on a Mac without the project's
virtual environment, open a test folder.

**Acceptance Scenarios**:

1. **Given** the dmg, **When** the user copies LAICA.app to Applications and opens it, **Then** the
   main window appears and a folder can be culled.
2. **Given** the app, **When** it analyses photos, **Then** background workers run as separate
   processes without opening further windows.
3. **Given** the app is started, **When** the About dialog is opened, **Then** it shows the same
   version as the dmg's name.

---

### User Story 2 - Description models on first start (Priority: P1)

The app does not contain the large description models. On first start it offers the download (as
the source version does), unless they are already in the user's LAICA data folder.

**Why this priority**: Keeps the download small (well under the 600–700 MB a bundled version would
be) while search and content grouping still work after one confirmation.

**Independent Test**: Start the app with empty temporary LAICA folders: the download offer appears;
after it, searches work.

**Acceptance Scenarios**:

1. **Given** no downloaded models, **When** the app starts, **Then** it offers the download; no
   network access happens before the user agrees (constitution I).
2. **Given** the models were downloaded by the source version, **When** the app starts, **Then** it
   uses them and offers nothing.

---

### User Story 3 - Built automatically (Priority: P2)

Pushing a version tag (`v0.2.0`) makes GitHub build the dmg on a Mac, run its self-check, and
attach it to that release. A manual run builds it without releasing.

**Why this priority**: The user publishes; building by hand on every release is error-prone.

**Independent Test**: Run the workflow manually: it ends green with the dmg as an artifact.

**Acceptance Scenarios**:

1. **Given** a tag `vX.Y.Z` matching the app's version, **When** it is pushed, **Then** the
   workflow builds, self-checks and attaches the dmg to the release `vX.Y.Z`.
2. **Given** a tag that does not match the app's version, **When** it is pushed, **Then** the
   workflow fails before building.

### Edge Cases

- The source version and the app use the same data folders; a newer catalog format opens
  read-only in the older one (existing behaviour); both should not run at the same time.
- macOS shows "cannot be opened because the developer cannot be verified": the README and the dmg
  explain right-click ▸ Open (unsigned, first step).
- The app is moved after the first start: nothing breaks (it stores no paths to itself).
- Intel Macs: not supported by this first build (Apple silicon only); stated in the file name.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: A build script MUST produce `LAICA.app` and `LAICA-<version>-macOS-arm64.dmg` from a
  clean checkout with one command.
- **FR-002**: The app MUST contain Python, all runtime libraries, the small models (faces, objects,
  main subject), the vocabularies and the licence texts; it MUST NOT contain the CLIP and
  Florence-2 model files.
- **FR-003**: The app MUST use the same per-user data and cache folders as the source version.
- **FR-004**: Worker processes MUST start correctly in the app (no extra windows, no endless
  respawning).
- **FR-005**: The app MUST offer a self-check (`--self-check`) that loads the bundled models and
  resources and exits with status 0 only if all are present and usable, without opening a window
  or touching the network.
- **FR-006**: The app's version MUST come from one place (`laica.__version__`) and appear in the
  bundle, the dmg name and the About dialog.
- **FR-007**: A GitHub Actions workflow MUST build the dmg on macOS for version tags and manual
  runs, run the self-check, upload the dmg, and attach it to the tag's release.
- **FR-008**: The bundle identifier and app metadata MUST contain no personal names.
- **FR-009**: The licences of all bundled components MUST be inside the app (Help ▸ About lists
  them, as now).

### Key Entities

- **App bundle**: `LAICA.app` (executable, Python, libraries, resources, Info.plist).
- **Disk image**: `LAICA-<version>-macOS-arm64.dmg` with the app and a link to Applications.
- **Build recipe**: the PyInstaller spec and the build script, versioned in the repository.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: The dmg is under 400 MB.
- **SC-002**: The app's self-check passes on the build machine and in CI (exit status 0).
- **SC-003**: The app starts to its main window in under 5 seconds on the build machine.
- **SC-004**: A tagged push produces a release with the dmg attached without manual steps.

## Assumptions

- First step only: macOS on Apple silicon, unsigned (users allow it once with right-click ▸ Open).
- The large models are downloaded on first start (existing download feature).
- PyInstaller is the build tool (most widely used; works for later Windows / Linux builds).
- The project's licence field ("LicenseRef-Proprietary") is unchanged; publishing terms are the
  user's decision.
