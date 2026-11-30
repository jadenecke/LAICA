# Feature Specification: Help Menu, Gesture Zoom and Quality-of-Life Improvements

**Feature Branch**: `002-help-zoom-qol`

**Created**: 2026-11-30

**Status**: Draft

**Input**: User description: "please add a help menue which shows the keyboard shortcuts, also enable regular zoom with touchpad and mouse wheel support and suggest other qol features"

## Context

Feature 001 (core culling gallery) is in place. It already has a "?" / F1 shortcut sheet that
closes on the next key press, a Help menu whose only entry opens that sheet, and a large view that
zooms in fixed steps (fit, 50 %, 75 %, 100 %) with keys and a double-click. This feature makes
help easy to find and keep open, adds smooth zoom with trackpad and mouse, and adds small
improvements that speed up a culling pass.

## Clarifications

### Session 2026-11-30

- Q: What should the plain mouse wheel (no modifier) do in the large view? → A: Zoom, anchored
  at the pointer. A two-finger trackpad swipe still pans when zoomed in.
- Q: What is the largest zoom level? → A: 200 %.
- Q: Which suggested quality-of-life additions are in scope? → A: All of them (User Stories 3–7).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Look up keyboard shortcuts from the Help menu (Priority: P1)

A photographer who is new to the application, or who forgot a key, opens the Help menu and
chooses "Keyboard Shortcuts". A reference window opens that lists every shortcut, grouped by where
it applies (gallery, large view, finalize overview, …). The photographer types a few letters such
as "reject" or "zoom" to narrow the list, and can leave the window open next to the photos while
learning the keys. The Help menu also has a short quick-start guide to the culling workflow and an
About entry.

**Why this priority**: Fast culling depends on the keyboard (constitution Principle VII). Users
who cannot find the shortcuts fall back to the mouse and slow down.

**Independent Test**: Open the Help menu with the mouse and with the keyboard, open the shortcut
reference, search for an action by name and by key, keep the window open while culling, and check
that every action in the application is listed.

**Acceptance Scenarios**:

1. **Given** the main window, **When** the user opens the Help menu, **Then** it offers "Keyboard
   Shortcuts", "Quick Start" and "About LAICA", each with its shortcut shown where it has one.
2. **Given** the shortcut reference is open, **When** the user types "rej", **Then** only actions
   whose name or key matches stay visible (e.g. "Reject"), still grouped by where they apply.
3. **Given** the shortcut reference is open, **When** the user types a key name such as "Z",
   **Then** every action bound to that key is shown, in every place it applies.
4. **Given** the shortcut reference is open, **When** the user clicks back into the gallery and
   keeps culling, **Then** the reference stays open and the culling keys work as usual.
5. **Given** the user is in the large view, **When** they open the shortcut reference, **Then**
   the large-view group is shown first.
6. **Given** the existing "?" / F1 sheet, **When** the user presses "?" or F1, **Then** the quick
   sheet still opens as before and points to the full reference in the Help menu.
7. **Given** a fresh start with no folder open, **When** the empty window is shown, **Then** it
   names the open-folder key and the help key.

---

### User Story 2 - Smooth zoom with trackpad and mouse wheel (Priority: P1)

In the large view, the photographer pinches on the trackpad, or turns the mouse wheel, to zoom in and out smoothly at the point under the fingers or the
pointer, instead of jumping between fixed steps. Once zoomed in, a two-finger swipe on the
trackpad pans around the photo. In the gallery, the same gestures make the thumbnails bigger or
smaller. The current zoom level is shown, and the existing keys keep working.

**Why this priority**: Checking focus is the most frequent reason to zoom. Doing it with the hand
already on the trackpad or mouse, exactly where the eye is, is faster than switching to the
keyboard. Without this, the large view feels broken to trackpad users.

**Independent Test**: Open a photo in the large view, pinch and Ctrl/Cmd+wheel to several zoom
levels, check that the point under the pointer stays in place, pan with a two-finger swipe, step
to the next photo and check the zoom is kept, then resize gallery thumbnails with the same
gestures.

**Acceptance Scenarios**:

1. **Given** a photo at fit-to-window in the large view, **When** the user pinches outwards on the
   trackpad, **Then** the photo zooms in smoothly and continuously, and the point between the
   fingers stays under the fingers.
2. **Given** a mouse with a wheel, **When** the user turns the wheel over the large view (with or
   without Ctrl/Cmd held), **Then** the photo zooms in or out by a steady amount per notch,
   anchored at the pointer.
3. **Given** the photo is zoomed in, **When** the user swipes with two fingers on the trackpad,
   **Then** the photo pans in that direction and stops at the photo's edges.
4. **Given** a photo at fit-to-window, **When** the user swipes with two fingers on the trackpad,
   **Then** nothing happens (no accidental zoom or photo change); swiping pans only when zoomed in.
5. **Given** any zoom level between fit and the largest allowed level, **When** the user zooms,
   **Then** the current level is shown as a percentage for a moment, and zooming stops at fit
   and at 200 %.
6. **Given** a zoom level reached by gesture (e.g. 63 %), **When** the user presses "+" or "−",
   **Then** the zoom moves to the next larger or smaller of the existing stops (fit, 50 %, 75 %,
   100 %, 200 %; stops at or below fit are skipped as today). "Z" and double-click still switch between fit and
   100 %.
7. **Given** a zoom level reached by gesture, **When** the user moves to the next photo, **Then**
   the zoom level and relative position are kept, as with the key-based zoom today.
8. **Given** the gallery, **When** the user pinches or turns the mouse wheel with Ctrl/Cmd held,
   **Then** the thumbnails grow or shrink smoothly within the existing size range, the selected
   item stays visible, and the size is remembered. The plain wheel and two-finger swipe still
   scroll the gallery.

---

### User Story 3 - Jump to the next undecided photo (Priority: P2)

After a first pass, the photographer wants to deal with the photos they skipped. One key moves to
the next unmarked photo, and another to the previous one, in both the gallery and the large view.

**Why this priority**: Constitution Principle VII lists "jump to next undecided" as a key action.
It saves many arrow-key presses on a second pass.

**Independent Test**: Mark some photos, leave gaps, press the jump keys and check that the
selection lands only on unmarked photos and respects any active filter.

**Acceptance Scenarios**:

1. **Given** unmarked photos after the current one, **When** the user presses the "next
   undecided" key, **Then** the selection moves to the next unmarked photo in the current order.
2. **Given** no unmarked photo after the current one, **When** the user presses the key,
   **Then** the search wraps to the start, and if no unmarked photo is left at all, a short
   message says so and the selection stays.
3. **Given** a filter is active, **When** the user jumps, **Then** only photos visible under the
   filter are considered.

---

### User Story 4 - Photo information in the large view (Priority: P2)

While judging a photo in the large view, the photographer toggles a small information panel
showing the file name, capture time, camera, lens, focal length, aperture, shutter speed, ISO,
the photo's position in the folder ("123 of 1,000"), and its mark and rating.

**Why this priority**: Shutter speed and aperture often explain blur or softness, and help
decide between near-identical shots. Today this needs another application.

**Independent Test**: Open a photo with full EXIF data and one without, toggle the panel, and
check the values and the placeholders for missing values.

**Acceptance Scenarios**:

1. **Given** the large view, **When** the user presses the info key, **Then** the panel appears
   in a corner without covering the middle of the photo, and the same key hides it again.
2. **Given** the panel is shown, **When** the user moves to the next photo, **Then** the panel
   stays and shows that photo's values.
3. **Given** a photo with missing values, **Then** those fields show a dash and no error appears.
4. **Given** the panel was shown when the application closed, **When** it is opened again,
   **Then** the panel is shown again.

---

### User Story 5 - Reopen recent folders (Priority: P3)

The photographer often returns to the same shoot. The File menu lists recently opened folders,
and a setting reopens the last folder when the application starts.

**Why this priority**: It saves a trip through the folder dialog on every start, but culling
works without it.

**Independent Test**: Open three folders, check the recent list and its order, move one folder
away, choose it from the list, and restart with the reopen setting on.

**Acceptance Scenarios**:

1. **Given** the user has opened folders before, **When** they open File > Open Recent,
   **Then** up to 10 folders are listed, most recent first, and choosing one opens it.
2. **Given** a listed folder no longer exists or its drive is not connected, **When** the user
   chooses it, **Then** a message says so and offers to remove it from the list.
3. **Given** the "reopen last folder on start" setting is on, **When** the application starts,
   **Then** the last folder opens; if it is not available, the empty window is shown with a
   short note.

---

### User Story 6 - Full screen and distraction-free view (Priority: P3)

The photographer switches to full screen to see the photos as large as possible, and hides the
menu and status bars so only the photos remain.

**Why this priority**: Constitution Principle IX asks for chrome that can be hidden. It helps on
small laptop screens but is not needed to cull.

**Independent Test**: Toggle full screen and the hidden-chrome mode in the gallery and the large
view and check that all culling keys keep working and that the state is restored.

**Acceptance Scenarios**:

1. **Given** any view, **When** the user presses the full-screen key, **Then** the window fills
   the screen; pressing it again restores the previous window size.
2. **Given** any view, **When** the user presses the hide-chrome key, **Then** the menu bar (where
   the platform allows) and status bar are hidden and the photo area grows; pressing it again
   shows them.
3. **Given** chrome is hidden, **When** the user marks a photo, **Then** the feedback that would
   have appeared in the status bar still appears briefly on top of the photo area.

---

### User Story 7 - Show the file in the system file manager (Priority: P3)

The photographer wants to open a photo in another application or check its location. One action
reveals the selected photo's files in Finder, Explorer or the Linux file manager, and another
copies the file path.

**Why this priority**: Occasional need; a convenience for handing a photo to an editor.

**Independent Test**: Select a JPG+RAW item, use both actions, and check that the file manager
shows the file and that the clipboard holds the path.

**Acceptance Scenarios**:

1. **Given** a selected item, **When** the user chooses "Show in file manager", **Then** the
   system file manager opens at the folder with the item's file selected (where the platform
   supports selecting a file).
2. **Given** a selected JPG+RAW item, **When** the user chooses "Copy file path", **Then** the
   clipboard holds the path of the JPG (or the RAW for a RAW-only item).

---

### Edge Cases

- A pinch or wheel zoom starts while only a low-resolution preview is shown: zoom works on the
  current image and sharpens when the better image arrives; the existing "preview only" notice
  still appears when the image is smaller than the chosen level.
- High-precision trackpads send many tiny scroll steps while a classic mouse sends coarse notches:
  both must give a similar zoom speed per amount of hand movement.
- Zooming past the limits: the zoom stops at fit and at the largest level without bouncing or
  flicker.
- A photo whose fit-to-window size is already above 200 % (small image, large screen): zoom in is
  not offered. Between 100 % and 200 % the enlarged pixels are shown as they are; the existing
  "preview only" notice applies when the source image is smaller than the shown size.
- A mouse wheel turned over the large view at fit zooms in, so a user who expected the wheel to
  change photos sees the zoom percentage and can zoom back out with the opposite turn.
- A pinch that ends between zoom stops leaves the zoom exactly there; it does not snap.
- A gesture over the gallery while a finalize overview or settings window is open does nothing to
  the gallery.
- Shortcut search with no matches shows "No shortcuts match" and clears with Escape or by
  deleting the text.
- The shortcut reference is open when the active view changes: its "current view first" order
  updates.
- Jump to next undecided with every photo marked: message, no movement.
- A recent folder sits on a network drive that is slow to answer: the menu opens at once, and the
  availability check happens when the folder is chosen.
- Full screen on a second monitor: full screen uses the monitor the window is on.

## Requirements *(mandatory)*

### Functional Requirements

**Help menu and shortcut reference**

- **FR-001**: The Help menu MUST contain "Keyboard Shortcuts", "Quick Start" and "About LAICA".
  Every entry that has a shortcut MUST show it.
- **FR-002**: "Keyboard Shortcuts" MUST open a reference window listing every registered action
  with its keys, grouped by the place it applies (gallery, large view, finalize overview, restore
  banner, everywhere). The group for the current view MUST be listed first.
- **FR-003**: The reference MUST have a search field that filters actions by name and by key as
  the user types, ignoring letter case.
- **FR-004**: The reference window MUST be able to stay open while the user works in the main
  window, MUST NOT capture culling keys while the main window has focus, and MUST close with
  Escape while it has focus.
- **FR-005**: The reference MUST be built from the same list of actions the application uses, so
  it can never show a key that does not work or miss one that does.
- **FR-006**: "Quick Start" MUST show a short in-app guide (one screen) covering open folder,
  move, keep/reject/rate, large view and zoom, and finalize, with the keys for each. It MUST work
  offline.
- **FR-007**: "About LAICA" MUST show the version, a statement that all processing is local, and
  the licences of bundled components. It MUST NOT contact the network.
- **FR-008**: The existing "?" / F1 quick sheet MUST keep working and MUST mention where the full
  reference is.
- **FR-009**: The empty window (no folder open) MUST show the keys for opening a folder and for
  help.

**Gesture and wheel zoom**

- **FR-010**: In the large view, a trackpad pinch MUST zoom continuously, anchored at the point
  between the fingers.
- **FR-011**: In the large view, the mouse wheel MUST zoom in steady increments per notch,
  anchored at the pointer, with or without Ctrl (Cmd on macOS) held. Ctrl/Cmd + high-precision
  scroll input (e.g. a trackpad) MUST also zoom, proportionally to its amount.
- **FR-012**: In the large view, a two-finger trackpad swipe without a modifier MUST NOT zoom or
  change the photo. Where the system cannot tell a trackpad swipe from a mouse wheel, the input
  MUST be treated as a mouse wheel (zoom).
- **FR-013**: When zoomed in, a two-finger trackpad swipe MUST pan the photo, stopping at its
  edges.
- **FR-014**: Zoom MUST be continuous between fit-to-window and 200 % and MUST stop at both ends.
  When fit-to-window is already above 200 %, the photo is shown at fit and zoom in is not
  offered.
- **FR-015**: The zoom level MUST be shown as a percentage while it changes and for about one
  second afterwards.
- **FR-016**: The keys "+" and "−" MUST move from any zoom level to the next larger or smaller
  stop (fit, 50 %, 75 %, 100 %, 200 %, skipping stops at or below fit); "Z" and double-click MUST keep switching between fit and 100 % at the pointer.
- **FR-017**: A zoom level reached by gesture MUST carry over to the next photo the same way the
  stepped zoom does today.
- **FR-018**: In the gallery, pinch and Ctrl/Cmd+wheel MUST change the thumbnail size smoothly
  within the existing range, keep the selected item visible, and remember the size. The plain
  wheel and two-finger swipe MUST keep scrolling.
- **FR-019**: Gesture and wheel zoom MUST meet the existing zoom budget: each visible update
  within 100 ms, and the view MUST follow the fingers without visible stutter.

**Quality-of-life additions**

- **FR-020**: Users MUST be able to jump to the next and the previous unmarked photo with one key
  each, in the gallery and the large view, within the active filter, wrapping at the ends.
- **FR-021**: When no unmarked photo is left, the jump MUST show a short message and not move.
- **FR-022**: In the large view, users MUST be able to toggle an information panel with one key,
  showing file name, capture time, camera, lens, focal length, aperture, shutter speed, ISO,
  position in the folder, mark and rating. Missing values show a dash.
- **FR-023**: The information panel's on/off state MUST be remembered across restarts.
- **FR-024**: The File menu MUST list up to 10 recently opened folders, most recent first.
  Unavailable folders MUST be reported when chosen, with an offer to remove them from the list.
- **FR-025**: A setting (off by default) MUST reopen the last folder at start.
- **FR-026**: Users MUST be able to toggle full screen with one key, in every view.
- **FR-027**: Users MUST be able to hide and show the menu bar (where the platform allows) and
  status bar with one key; short feedback for marks MUST still appear while they are hidden.
- **FR-028**: Users MUST be able to reveal the selected item's file in the system file manager
  and copy its path.
- **FR-029**: Every new action in this feature MUST have a keyboard shortcut, appear in the
  shortcut reference and the "?" sheet, and keep one meaning per place (constitution
  Principle VII).

**General**

- **FR-030**: This feature MUST NOT change, move or delete photo files, and MUST NOT contact the
  network.
- **FR-031**: All behaviour MUST be the same on Windows, macOS and Linux, except where the
  platform has no equivalent (e.g. no trackpad gestures), which MUST be noted in the
  documentation.

### Key Entities *(include if feature involves data)*

- **Shortcut reference entry**: an action's title, its keys, and the places it applies; derived
  from the application's action list, not stored separately.
- **Zoom state**: zoom as a continuous scale between fit and 200 %, plus the
  relative position in the photo; replaces the fixed list of steps while keeping them as stops.
- **Recent folders list**: up to 10 folder paths with the time each was last opened; stored with
  the user's settings.
- **View preferences**: information panel on/off, chrome hidden or shown, reopen-last-folder
  setting.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A first-time user finds the shortcut for any named action through the Help menu in
  under 15 seconds.
- **SC-002**: 100 % of the application's actions appear in the shortcut reference, and every key
  shown there works (checked automatically).
- **SC-003**: Pinch and wheel zoom update the view within 100 ms per change (95th percentile on
  a 24 MP photo), and the point under the pointer moves by no more than 2 screen pixels during a
  zoom.
- **SC-004**: A user can zoom into a chosen detail of a photo with one gesture and back out with
  one gesture, without touching the keyboard.
- **SC-005**: On a second pass over 1,000 photos with 100 left unmarked, the user reaches each
  unmarked photo with one key press.
- **SC-006**: Opening a recent folder takes at most two clicks or one menu and one key.
- **SC-007**: The existing performance budgets of feature 001 (P1–P7) still hold.

## Assumptions

- "Regular zoom" means continuous zoom between fit-to-window and a largest level, in addition to
  the existing fixed stops, not instead of them.
- In the large view the mouse wheel always zooms (user decision); in the gallery only
  Ctrl/Cmd+wheel resizes thumbnails and the plain wheel keeps scrolling, because the gallery must
  scroll.
- 200 % is the largest zoom level; above 100 % pixels are enlarged, which helps judge focus on
  high-resolution displays.
- Trackpad pinch and two-finger swipe are available on macOS and on Windows and Linux with
  precision trackpads; where the system does not report gestures, the wheel and keys still work.
- The quick-start guide and About screen are short, bundled with the application and not
  translated in this feature (English only, like feature 001).
- Recent folders and view preferences are stored per user alongside the existing settings, not
  in the photo folders.
- Out of scope, as separate features: side-by-side compare of several photos, user-customisable
  shortcuts, histogram and clipping warnings (part of the analysis feature), and a filmstrip in
  the large view.
