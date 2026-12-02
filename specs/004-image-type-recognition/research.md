# Research: Image Type Recognition

**Feature**: [spec.md](spec.md) · **Plan**: [plan.md](plan.md)

Decisions T1–T12, referenced from the plan, data model and contracts. Sources: the user's sample
files in `testdata/` (Fujifilm X-T5) and the ExifTool tag documentation for FujiFilm, Canon,
Nikon, Sony, Olympus/OM System, Panasonic and EXIF (exiftool.org/TagNames, read 2026-12-02).

## Findings from the samples (testdata/, X-T5 firmware 2.00)

| Sample | PictureMode (0x1031) | CompositeImageMode (0x1150) | Count (0x1151/2) | ExposureCount (0x1032) | MultipleExposure (0x1037) | AutoBracketing (0x1100) | Sequence (0x1101) | DriveSettings (0x1103) | EXIF CompositeImage (0xA460) |
|---|---|---|---|---|---|---|---|---|---|
| HDR/DSCF0243, 0245 (RAF + JPG) | 0x30 HDR | 128 HDR | 3 / 3 | 1 | – | 0 | 0 | 0 | 2 (JPG) |
| merge/DSCF9988.JPG | 0 Auto | 1024 Multi-exposure | 4 / 4 | 4 | 3 Light | 0 | 0 | 0 | 2 |
| merge/DSCF9984–9987.RAF | 0 Auto | – | – | 1 | – | 0 | 0 | 0 | – |
| regular/DSCF0246, 0247 (CH burst) | 0x300 Manual | – | – | 1 | – | **1** | **1, 2** | 0x0F010302 / 0x0F010102 (DriveMode 2 = Continuous High, speed 15) | 1 |

- Fujifilm's maker notes are in the JPG and in the JPEG embedded in the RAF (exifread does not
  reach them inside the RAF; LAICA's RAF reader already extracts that JPEG).
- In continuous drive Fujifilm sets AutoBracketing = 1 and a sequence number: a burst must be
  recognised from the drive mode (clarification Q3), not from the bracketing flag.
- A multiple exposure's result is a separate JPG under the next file number; its sources carry
  no marking.

### testdata/mixed (224 photos, 2026-12-03)

| Files | Markings | Meaning |
|-------|----------|---------|
| 0363–0366 | nothing | 4 single photos |
| 0367–0369 | PictureMode 0x30, CompositeImageMode 128, 3 frames | 3 in-camera HDRs (one file each) |
| 0370–0383 | AutoBracketing 1, seq 1–14, DriveMode 1 (CL) | CL burst → plain |
| 0384–0399 | AutoBracketing **2**, seq 1–16, DriveMode 2 (CH) | CH burst → plain |
| 0400–0408 | AutoBracketing 1, seq 1–9, single drive, bias 0, +4…+1, −1…−4 EV | AE bracket (base first) |
| 0409–0420 | … ISO 2500 / 5000 / 1250, seq restarts every 3 | 4 ISO brackets |
| 0421–0438 | … FilmMode 0x000 / 0x200 / 0x120 | 6 film-simulation brackets |
| 0439–0447 | … WhiteBalanceBracketing 767 | 3 WB brackets |
| 0448–0450 | … DynamicRangeSetting 0, AutoDynamicRange (0x140B) 100 / 200 / 400 | DR bracket |
| 0451–0553 | … nothing else changes; seq runs of 25, 26, 30, 11, 11; gaps ≤ 4 s | 5 focus brackets |
| 0554–0584 | AutoBracketing 1, seq 1–31, DriveMode 1 (CL), portrait | **hand-held panorama shot as a CL burst** |
| 0585–0586 | PictureMode 0x16, CompositeImageMode 32, 20 / 38 frames, 120°, direction 4 | 2 in-camera panoramas (JPG only) |

Consequences: Fujifilm records no focus-bracket tag (kind by elimination); DR steps are in
0x140B; a panorama can be a burst, so continuous drive excludes brackets but not panoramas; the
pan advances by small steps, so the panorama rule needs a total-span criterion instead of a
large minimum step.

## T1 — Reading maker notes: own reader, not exifread's decoding

- **Decision**: A small, pure-Python maker-note reader (`core/makernotes.py`) walks the EXIF TIFF
  structure (APP1 of a JPEG, the embedded JPEG of a RAF, IFD0/EXIF of TIFF-based RAWs such as NEF,
  ARW, ORF, RW2, DNG, and the CR3 CMT boxes already parsed for metadata), finds the MakerNote
  (0x927C) with its absolute offset, recognises the maker by its header, and reads only the tags
  this feature needs:
  - Fujifilm: header "FUJIFILM" + IFD offset; offsets relative to the maker note; little-endian.
  - Canon: plain IFD; offsets relative to the TIFF header; arrays CameraSettings (0x0001),
    ShotInfo (0x0004), Panorama (0x0005), FileInfo (0x0093).
  - Nikon (type 3): "Nikon\0" + version + embedded TIFF header; offsets relative to it.
  - Sony: "SONY DSC \0\0\0" (or plain) + IFD; offsets relative to the TIFF header.
  - OM System / Olympus: "OLYMPUS\0II" / "OM SYSTEM\0…" + IFD with sub-IFDs CameraSettings
    (0x2020) and ImageProcessing (0x2040); offsets relative to the maker note.
  - Panasonic: "Panasonic\0\0\0" + IFD; offsets relative to the TIFF header.
  - Standard EXIF: CompositeImage 0xA460, CompositeImageCount 0xA461.
- **Rationale**: exifread decodes some makers' notes (and names Fujifilm tags inconsistently, e.g.
  0x1100 as "MotorOrBracket"), not Sony/Panasonic arrays, and not maker notes inside RAFs. Reading
  a handful of documented tags ourselves is small, fast, deterministic, works the same in the
  process pool, and is testable with generated files (clarification: other makers verified with
  generated test files only). No new dependency (exiftool would be an external binary).
- **Alternatives considered**: bundling ExifTool (Perl runtime, large, external process per file —
  too slow for a 1,000-photo load and a new platform dependency); exifread's maker-note decoding
  (partial, vendor-dependent naming).

## T2 — What is read, and when

- **Decision**: The metadata pass (feature 001, `decode_pool.metadata_batch_task`) also returns a
  `ShotInfo` per item: exposure time, f-number, ISO, exposure compensation, focal length, focus
  distance or position where recorded, drive mode, bracketing flag and sequence number, bracket
  kind and step where recorded, composite mode / subtype / frame count, multiple-exposure mode,
  pixel-shift shots, panorama direction, camera body (make, model, serial). It is stored with the
  item in the catalog (cached for unchanged files) — the same pass, no extra file opens.
- **Rationale**: Types must appear with the other photo information (SC-004, perf P4: no extra
  per-item work on the GUI thread or extra passes during a load). The parsing cost is a few
  hundred microseconds per file in the worker processes.

## T3 — Type classification per item (camera markings)

- **Decision**: `core/imagetypes.py` maps `ShotInfo` to an `ImageType` (kind + subtype + details +
  evidence) with an ordered rule table per maker ([contracts/type-markings.md](contracts/type-markings.md)):
  composite markings first (Fujifilm CompositeImageMode / PictureMode, Sony HDR, Nikon HDR,
  OM StackedImage, Panasonic HDR / MergedImages / VideoBurstMode, Canon EasyMode HDR, EXIF
  CompositeImage), then sequence markings (bracket mode / release mode / burst mode with sequence
  number), then plain. Continuous drive without a stepping setting is a burst → plain (Q3). A
  JPG+RAW pair takes the richer of its files' markings; the pair never gets two types (FR-003).
- **Rationale**: Ordered, documented, unit-testable rules; one place for maker knowledge (FR-023).

## T4 — Stacks from camera markings

- **Decision**: `core/stacks.py` (pure) forms stacks in capture order per camera body:
  - **Camera brackets**: consecutive items whose bracket marking is set and whose sequence numbers
    run 1, 2, … within a short time (≤ 2 s between frames by default, ≤ 30 s for focus brackets)
    form one stack; a sequence number restarting at 1, a different body, or a longer gap ends it.
    Kind from the maker's bracket mode (AE, ISO, WB, film simulation / picture style, DR / DRO,
    flash, aperture, focus) or from the stepping setting when the maker records none.
  - **Composite with separate sources** (Fujifilm multi-exposure, Panasonic/OM merged images when
    sources are kept): the result's recorded frame count *n* and the *n* items immediately before
    it from the same body, within 5 minutes, with the same focal length; result on top (cover).
  - **Composite in one file** (in-camera HDR saved as one RAF/JPG, pixel shift result): no stack,
    type only (spec edge case).
- **Rationale**: Uses only what the camera recorded; conservative (FR-018).

## T5 — Pattern-based brackets (unmarked)

- **Decision**: Consecutive frames of one body within ≤ 2 s of each other (≤ 30 s for focus),
  single-shot or bracket drive (never continuous drive), same focal length, and:
  - **exposure / ISO bracket**: exposure compensation, shutter, aperture or ISO step monotonically
    or in the 0/−/+ order by a regular amount (≥ 1/3 EV), 3–9 frames;
  - **focus bracket**: identical exposure, focus distance/position changing monotonically (where
    recorded), and the framing unchanged (descriptor similarity ≥ 0.9 between neighbours);
  - framing unchanged for all brackets (descriptor similarity ≥ 0.8 between neighbours).
  Result: a stack with origin SUGGESTED. Values are provisional until calibrated on the user's
  bracket samples (as feature 003's thresholds were).
- **Rationale**: The spec's patterns, translated into checkable rules; bursts (continuous drive,
  no stepping) never qualify (FR-018).

## T6 — Hand-held panoramas from image content (clarification Q2)

- **Decision**: For candidate runs (same body, same focal length, exposure within ±1/3 EV, gaps
  ≤ 30 s, 3+ frames, not in a camera bracket; continuous drive allowed — mixed 0554–0584 is a
  panorama shot as a CL burst), the decode pool measures the shift between neighbouring frames
  with **phase correlation** of their cached thumbnails (256 px greyscale, Hann window, NumPy
  FFT): each step is a translation of at most 75 % of the frame along one axis with a clear
  correlation peak and little shift across it. A run whose steps go the same way and add up to
  more than a frame width (contract stack-rules.md `PANO_*`) is suggested as a panorama (origin
  SUGGESTED); bursts and focus brackets of a static scene add up to almost nothing. Computed at
  `Priority.ANALYSIS` after the descriptors, cached per pair (signature of both files).
- **Rationale**: Deterministic, CPU-only (~1 ms per pair), local (Principle I); robust to the
  exposure changes of a pan; uses thumbnails already on disk.
- **Alternatives considered**: feature matching (ORB/SIFT, needs OpenCV, slower); descriptor
  similarity alone (cannot tell a pan from a burst of a moving subject); deferring to image
  recognition (rejected by the user, Q2).

## T7 — Stacks in the gallery: collapsed by filtering, not a new model

- **Decision**: The gallery model keeps one row per item. The filter proxy hides the non-cover
  members of **closed** stacks; an opened stack shows all members in place. The delegate paints a
  stack tile (cover + count badge + kept/rejected/unmarked counts + type badge) for a closed
  stack's cover. Decision targets expand: a closed stack's cover means all its members.
- **Rationale**: Selection, keys, groups, bands, comparison candidates, filters and the large view
  all keep working unchanged on visible rows; only "what a visible row stands for" changes.
- **Alternatives considered**: a tree model or a separate stack row type (would touch every
  feature 001–003 code path that assumes one row = one item).

## T8 — Stacks and groups

- **Decision**: Grouping (feature 003) treats a stack as one unit: `suggest` segments with the
  stack's cover as the representative of all its members, and no group boundary may fall inside a
  stack; group edits that move a stack member move the whole stack.
- **Rationale**: FR-012; keeps the existing grouping rules.

## T9 — Persistence and corrections

- **Decision**: Catalog schema v3: `item_shot` (ShotInfo + signature + reader version),
  `stack` (id, folder, kind, origin CAMERA / SUGGESTED / CONFIRMED / USER, cover key),
  `stack_member` (item → stack, position), `stack_dismissed` (member-set hash of dissolved
  suggestions, FR-017), `pano_pair` (cached shift results). User edits (confirm, split, merge,
  remove frame, dissolve, set cover) are `StackChange`s in the shared undo history; recognition
  never overrides USER/CONFIRMED stacks (as USER groups in feature 003).

## T10 — Keys (constitution VII)

- **Decision**: E opens / closes the stack under the selection (Enter on a closed stack's tile
  opens it too; Esc closes an open stack when no filter is active); Alt+Shift+Down/Up next /
  previous stack; Shift+E makes the frame the cover; T stacks the selected photos (or merges the
  selected stacks); Shift+O takes the selected frames out of their stack; Shift+K confirms a
  suggested stack; Shift+U dissolves a stack; Mod+5 / Mod+6 / Mod+7 / Mod+8 filter composites /
  brackets / panoramas / plain photos. All free in G, L, C today
  ([contracts/keyboard-shortcuts.md](contracts/keyboard-shortcuts.md)).

## T11 — Export layout

- **Decision**: Within a group's export folder (or `Singles`), every stack with ≥ 2 kept frames
  gets a sub-folder named "<Kind> <HH-MM-SS>" of its first frame (e.g. "Exposure bracket
  09-41-12", "Panorama 10-02-40", "Multiple exposure 17-19-14"), sanitised and made unique like
  group folders; a stack with one kept frame is loose (clarification Q5). The export overview
  lists stack sub-folders under their group.

## T12 — Generated test files for other makers (clarification)

- **Decision**: `tests/helpers/makernotes.py` writes JPEGs whose EXIF (built byte by byte, so the
  maker note's absolute offsets are known) carries each maker's documented markings: Canon
  (CameraSettings EasyMode / FocusBracketing, ShotInfo AEB, FileInfo BracketMode/Value/ShotNumber,
  Panorama), Nikon (ShootingMode bits, HDRInfo, exposure bracket value), Sony (HDR, ReleaseMode,
  SequenceNumber, Panorama), OM System (StackedImage, SceneMode, SpecialMode panorama), Panasonic
  (BurstMode, SequenceNumber, BracketSettings, HDR, MergedImages, MultiExposure, VideoBurstMode,
  FocusBracket, SweepPanoramaDirection), Fujifilm (all tags of the table above) and EXIF
  CompositeImage. Real samples of the user's Fujifilm (testdata/, not committed) are used in an
  opt-in test when present.
