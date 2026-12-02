# Research: Photo Groups, Best-of-Group Comparison and Grouped Export

**Feature**: [spec.md](spec.md) · **Plan**: [plan.md](plan.md)

Decisions are numbered G1–G14 and referenced from the plan, data model and contracts.

## G1 — How to judge "looks alike" on a CPU, locally

- **Decision**: Classical image descriptors computed from the 512 px thumbnail LAICA already
  caches: a 64-bit DCT perceptual hash of the 32×32 luminance image, an 8×8 grid of mean Lab
  colours, and a coarse HSV histogram (8×4×4 bins). Similarity of two photos is a weighted score
  in 0–1 from the three parts (contract [grouping-rules.md](contracts/grouping-rules.md)).
  Computation uses NumPy (already installed as a dependency of rawpy) and Pillow; about 1–3 ms per
  photo when the thumbnail is cached.
- **Rationale**: Bursts and "same scene from a slightly different spot" have very similar global
  layout and colour; these descriptors capture that well, are deterministic (testable with the
  synthetic fixtures), need no new dependency, no model file and no download (Principle I: a model
  download would have to be opt-in), and are far inside the CPU budget (Principle V). The spec's
  bias towards splitting (FR-004) means weaker recall is acceptable: a missed join costs one merge
  key press, a wrong join costs trust.
- **Alternatives considered**:
  - *Small CNN embedding (e.g. MobileNetV3-small via ONNX Runtime, ~10 MB model)*: better at
    "same subject, different background/angle", but adds a ~15–50 MB runtime dependency per
    platform, a bundled model with its own licence, and non-deterministic numerics across CPUs
    that complicate tests. Kept as a future drop-in behind the same `Descriptor` /
    `similarity()` interface if the reference-set evaluation (SC-001) shows too many splits.
  - *CLIP-style embeddings*: would also enable content-based names (deferred US5 part), but
    models are 150–600 MB; out of proportion for this revision.
  - *Feature matching (ORB/SIFT keypoints)*: robust to angle changes but 20–100 ms per pair and
    needs OpenCV; too slow for chains of thousands of comparisons.

## G2 — Grouping algorithm

- **Decision**: Sequential segmentation in capture order, per day. Consecutive photos *a → b*
  join the same group only if:
  1. same calendar day (local capture date), **and**
  2. time gap Δt ≤ `HARD_GAP` (120 s), **and**
  3. either Δt ≤ `BURST_GAP` (2 s) and similarity(a, b) ≥ `S_BURST` (0.70), or
     similarity(a, b) ≥ `S_NEAR` (0.85),
  4. **and** similarity(b, anchor) ≥ `S_ANCHOR` (0.70), where *anchor* is the group's first
     photo (stops slow drift, e.g. a pan across a landscape, from chaining unrelated frames).
  Otherwise *b* starts a new group. Values are provisional and calibrated on the reference set
  before release; they are versioned (`GROUPING_VERSION`) so stored suggestions can be refreshed.
- **Rationale**: Series are by nature contiguous in time. Requiring *both* time and look (and a
  hard time break) implements "err on the side of more groups"; the anchor check prevents the
  classic chaining failure of single-linkage clustering. O(n) and trivially incremental.
- **Alternatives considered**: Agglomerative / DBSCAN clustering over all photos of a day
  (finds "same bird an hour later" but groups unrelated look-alikes and is O(n²)); pure time
  gaps (cannot tell bird from person seconds apart, scenario US1-2).

## G3 — Progressive grouping (FR-005)

- **Decision**: Two stages. (a) As soon as the metadata pass has settled, a **time-only**
  grouping is applied: join only when Δt ≤ `BURST_GAP` and same day (conservative). (b)
  Descriptors are computed in the decode pool in batches of 32 at background priority, after the
  metadata pass (never during a folder load, perf P4). When all descriptors of a day are known,
  that day is re-segmented with G2 and the gallery updates without moving the current selection.
- **Rationale**: Users see series immediately for bursts; refinement fills in. Re-segmenting per
  day keeps updates local.
- **Alternatives considered**: Waiting for all descriptors (blank period); updating per photo
  (gallery reshuffles constantly).

## G4 — Descriptor source and cache

- **Decision**: Descriptors are computed in `decode_pool` (`descriptor_batch_task`) from the
  cached 512 px thumbnail (decoded with Pillow draft mode; the thumbnail is generated first if
  missing), after applying EXIF orientation. They are stored in the catalog table
  `item_descriptor` keyed by the item's file signature (primary file name, size, mtime) and
  `DESCRIPTOR_VERSION`, ~600 bytes per photo. Unchanged photos are never re-analysed (FR-006,
  Principle V, SC-003).
- **Rationale**: Thumbnail decode is the dominant cost and is already cached on disk; storing in
  the catalog keeps descriptors with the item and lets them survive cache eviction.
- **Alternatives considered**: Files in the thumbnail cache directory (evicted with the cache,
  more files); computing from full previews (5–20× slower, no quality gain for global layout).

## G5 — Persisting groups and user edits (FR-016)

- **Decision**: Schema version 2 adds `photo_group` (id, folder, name, user_named, origin
  `SUGGESTED|USER`, created/updated) and `group_member` (folder, item key, group id). A group
  becomes `USER` as soon as the user merges, splits, moves photos into/out of it or renames it.
  Automatic (re)grouping only re-segments runs of photos that are **not** in a `USER` group;
  photos added later never join a `USER` group (spec edge case). Suggested names are computed,
  not stored, unless the user typed one.
- **Rationale**: Clear rule for "corrections survive regrouping"; minimal stored state.
- **Alternatives considered**: Storing only diffs against the suggestion (fragile when thresholds
  or descriptors change); storing every suggested group (needless writes; names would go stale).

## G6 — Undo of grouping changes (FR-015)

- **Decision**: Generalise `DecisionHistory` to hold a union of `DecisionChange` and a new
  `GroupingChange` (before/after group records and member assignments of the affected groups).
  Grouping and decisions share one undo stack and one `Mod+Z`, in the order the user made them.
- **Rationale**: One history matches the user's mental model ("undo my last action").
- **Alternatives considered**: Separate undo for groups (two meanings for Mod+Z, constitution VII
  conflict).

## G7 — Gallery presentation (FR-007)

- **Decision**: Groups flow continuously in the existing virtualised grid (no forced row
  breaks). The delegate paints a faint background band behind each multi-photo group,
  alternating between two tints (`GROUP_TINT_A/B`, ~3–4 % lighter than the background), joined
  across neighbouring cells of the same group and rounded at group start and end. Singles have
  no band. The first photo of a group shows a small, dim name pill in its top-right corner; the
  first photo of a day shows the date in that pill and a 2 px accent mark on its left edge. The
  gallery's order becomes: groups by first capture time, members by capture time.
- **Revision (2026-12-01)**: bands slightly stronger (`GROUP_TINT_A/B` ~4–6 % lighter); the name
  pill on the image is replaced by a title strip at the top of the band (cells grow by 18 px while
  bands are shown); the current photo's group is drawn in `GROUP_CURRENT` with a bold title.
- **Revision 3 (2026-12-02)**: bands lighter on request (`GROUP_TINT_A/B` ~11–14 % lighter than the
  background; current-group and drop blues to match; a selected cell is lighter still).
- **Revision 2 (2026-12-01)**: the name is drawn by the list over the finished cells, across all of
  the group's photos in that row, directly above the tallest photo, in a slightly larger font; the
  gallery with bands uses free item positions with a `GROUP_HGAP` (20 px) gap at every group
  boundary; the thumbnail box follows the shoot (landscape-shaped when ≥ 90 % of photos are
  landscape), so bands carry no empty space above the photos.
- **Revision (US7)**: the user asked for a row per group as a second mode, the **group gallery**
  (G). It reuses the same virtualised list with free item positions (`QListView` free movement,
  `setPositionForIndex`): each group starts a new row below a painted header; positions are
  recomputed on every layout (width, thumbnail size, filter). Placing 1,000 photos takes ~2 ms;
  selection, keyboard navigation, thumbnails and every action keep working. The banded gallery
  stays for fixing groups.
- **Rationale**: "Only slightly visually differentiated" (spec) and keeps thumbnail space and
  scrolling performance unchanged; a shoot with many singles stays a calm grid.
- **Alternatives considered**: Each group on its own row(s) with headers (clear, but wastes most
  of the width for singles and needs a custom non-uniform layout, breaking the 1,000-item
  virtualisation budget); collapsible stacks (hides photos, conflicts with "photos stay the
  focus").

## G8 — Drag and drop (FR-013)

- **Decision**: The gallery list accepts internal drags of the selected photos. Dropping on a
  photo moves the dragged photos into that photo's group. Dropping in the outer quarter of a cell
  that is at a group boundary (the edge facing the other group), or on the gap between two cells of
  different groups, creates a new group there. A drop indicator shows which of the two applies.
  External drags (files from the OS) keep opening folders as before.
- **Rationale**: Covers "drag to another group" and "drop between groups" with one gesture.
- **Alternatives considered**: Drop targets in the sidebar only (far from the photos).

## G9 — Comparison view (US3)

- **Decision**: A new stack page `CompareView` with up to four `CompareTile`s in a 2×2 grid (one
  or two remaining → side by side, larger). Tiles show the screen-size previews the large view
  uses (`screen_cache`, prefetch for the next page). Zoom is synchronised: one shared scale
  (relative to full size) and relative centre, each tile clamping to its own photo (reuses
  `core/zoom.py`). A new shortcut context `C`. Candidates: the selection if more than one photo
  is selected, else group members with at least the comparison threshold (default 1 star,
  remembered); if none, kept photos; if none, all members. Removing (X) rejects the photo (spec
  clarification) and refills the grid.
- **Rationale**: Reuses the loupe's rendering and zoom; separate context keeps keys unambiguous.
- **Alternatives considered**: A modal dialog (blocks the sidebar and undo); reusing the gallery
  with a filter (no side-by-side zoom).

## G10 — Pointer input in the comparison

- **Decision**: At fit: wheel and two-finger swipe slide through candidates (one page per notch /
  per swipe of ≥ 120 px). When zoomed: swipe pans (all tiles), Mod+wheel and pinch zoom at the
  pointer, as in the large view; the plain wheel still slides. Click focuses a tile; double-click
  zooms fit ↔ 100 % at the click point.
- **Rationale**: Spec FR-019 asks for wheel/swipe sliding; zoom keeps the gestures users learned
  in feature 002 except the plain wheel, which here slides.

## G11 — Export: moving files safely (FR-025–FR-033)

- **Decision**: New module `core/export.py`, the **second** module allowed to remove/move files
  (ruff `banned-api` per-file exemption and `test_removal_isolation` allow-list), with the same
  two-phase pattern as finalize: `plan_export()` is pure; `execute(plan, ExportConfirmation)`
  requires a confirmation created only by the export overview. Per file:
  - same volume (`st_dev` equal): on POSIX `os.link(src, dst)` then `os.unlink(src)` (link
    refuses to overwrite), on Windows `os.rename` (refuses to overwrite); if hard links are not
    supported (FAT/exFAT, some network shares) fall back to the cross-volume path;
  - other volume: copy to `<target>/.<name>.laica-part` while hashing (SHA-256), fsync, re-read and
    compare hash and size, link/rename to the final name without overwriting, then remove the
    source;
  - before each file the source's size and mtime are re-checked against the plan (changed →
    skipped and reported).
  All files of a photo (JPG, RAW, sidecars) move together; if one fails, files of that photo that
  already moved are moved back, so a photo is never split between source and target. Cancel stops
  between photos.
- **Rationale**: Constitution III ("any operation that moves images out of the user's folders
  MUST ask for confirmation"; "never overwrite an existing file silently"). Link/unlink and
  Windows rename give no-clobber semantics without races; hashing protects cross-volume moves.
- **Alternatives considered**: `shutil.move` (overwrites on POSIX, no verification); extending
  `finalize.py` (mixes trash removal and moving; harder to review); copy-only (rejected by the
  user, Q2).

## G12 — Export layout and names

- **Decision**: Target default `<parent>/<folder name> — export` (never inside the source
  folder). One sub-folder per group with ≥ 2 members, named after the group; groups of one photo
  go to `Singles`. Folder names are sanitised for all three systems (forbidden characters
  `<>:"/\|?*` and control characters replaced by `-`, trailing dots/spaces removed, Windows
  reserved names like `CON` get a `_` suffix, max 120 characters) and made unique within one
  export with ` (2)`, ` (3)` …; a same-name folder already in the target is reused (clarification
  2026-11-30), so repeated exports collect a group in one folder. File name clashes in a sub-folder get ` (2)` before the extension, applied to all
  files of a photo alike so JPG/RAW/XMP keep matching base names. Details in
  [export-layout.md](contracts/export-layout.md).
- **Rationale**: Predictable, documented, user-visible (constitution Output Standards).

## G13 — After the export

- **Decision**: Moved photos are removed from the source folder's session in the catalog (as
  finalize does for trashed photos), and an `export_log` row per photo records target path, mark,
  rating and group name. Undo history entries for moved photos are dropped (undo does not move
  files back; the summary says so).
- **Rationale**: Spec US4-8/9; keeps the gallery consistent with the folder.

## G14 — Unrated filter and clickable filters (US6)

- **Decision**: `GalleryFilterProxy` gains `unrated_only`; choosing it clears `min_rating` and vice
  versa. New action `filter.unrated` (Mod+4). The sidebar's Filter section becomes always visible
  with clickable chips (Kept, Rejected, Unmarked, Unrated, ★1–★5, Clear) that call the same
  actions; the active ones are highlighted.
- **Rationale**: Minimal extension of the existing filter model; keyboard and mouse share actions.
