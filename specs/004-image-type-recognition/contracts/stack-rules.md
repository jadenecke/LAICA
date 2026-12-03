# Contract: Stack Rules

What `core/stacks.py` guarantees (research T4–T6, T8, data-model.md Stack). Thresholds are
provisional until calibrated on the user's bracket and panorama samples; any change bumps
`STACKS_VERSION`.

## Inputs

Items with capture time, file name, `ShotInfo`, `ImageType`, descriptors (feature 003) and cached
panorama shifts; the stored stacks (CONFIRMED / USER kept as they are).

## Constants (version 1)

| Name | Value | Meaning |
|------|-------|---------|
| `BRACKET_GAP` | 2 s | Max gap between frames of an exposure / ISO / WB / … bracket |
| `FOCUS_GAP` | 30 s | Max gap between frames of a focus bracket |
| `PANO_GAP` | 30 s | Max gap between panorama frames |
| `COMPOSITE_WINDOW` | 300 s | Sources of a separate composite lie within this time before it |
| `MIN_STEP_EV` | 1/3 EV | Smallest exposure step counted as a (camera) bracket |
| `PATTERN_MIN_STEP_EV` | 2/3 EV | Smallest step of an **unmarked** bracket (auto-exposure wobble never qualifies, FR-018) |
| `SAME_FRAMING` | 0.80 | Descriptor similarity between neighbours of a bracket |
| `SAME_FRAMING_FOCUS` | 0.90 | … of a focus bracket |
| `PANO_STEP_MAX` | 75 % | Largest shift along the pan axis between neighbouring frames (frames must overlap) |
| `PANO_CROSS` | ≤ 10 % per step | Shift across the pan axis |
| `PANO_SPAN` | ≥ 80 % | Total shift along the pan axis over the run (it covers more than one frame) |
| `PANO_DIRECTION` | ≥ 80 % | Share of non-zero steps that go the same way |
| `PANO_PEAK` | 0.08 | A step with a weaker phase-correlation peak is *uncertain* (dark or plain frames): it keeps the run together but neither counts for the span nor can fail it |
| `PANO_UNCERTAIN` | ≤ 25 % | Share of uncertain steps a panorama may have |
| `PANO_MIN_FRAMES` | 3 | |
| `PANO_ROW_TURN` | 0.05 | A step this far back along the pan axis starts a new row |
| `PANO_ROW_OVERLAP` | ≥ 50 % | Neighbouring rows of a multi-row panorama must cover this share of the same stretch |

Calibrated on `testdata/mixed` (2026-12-03, checklists/validation.md) (the hand-held panorama DSCF0554–0584 has many
small steps, the focus brackets and bursts beside it must stay below `PANO_SPAN`). First measurement
(256 px thumbnails): the panorama spans 3.98 frame widths; CL / CH bursts, focus and ISO brackets
and singles span at most 0.34 (≤ 0.08 sideways).

## Rules

1. **Order and bodies**: items are processed in capture order (then file name) per camera body
   (make + model + serial); a stack never spans bodies or days.
2. **Camera brackets**: consecutive bracket frames (ImageType SEQUENCE_FRAME / bracket) with
   sequence numbers 1, 2, … form one CAMERA stack; sequence 1 again (or, without sequence numbers,
   a repeated bracket value), another body, another photo of the same body in between, or a longer
   gap starts a new one. Gaps: ≤ `FOCUS_GAP` while the kind is open; once the run's kind is a quick
   bracket (exposure, ISO, WB, film, DR, flash, aperture) it is split at gaps longer than
   `BRACKET_GAP` + the previous frame's exposure time.
3. **Bursts are never brackets**: continuous drive without a stepping setting is plain.
4. **Separate composite**: a result whose camera also saves the sources as files — a multiple
   exposure (Fujifilm, verified on the merge sample) — with frame count *n* > 1 and the *n* items directly
   before it (same body, same focal length, within `COMPOSITE_WINDOW`, not composites themselves)
   form one CAMERA stack, result as cover. If fewer than *n* are present, those present are used
   if they form an unbroken run; else no stack.
5. **One-file composites** (in-camera HDR, in-camera panorama, pixel-shift result, focus / low-light
   stacks, EXIF general composite) are not stacks — mixed 0367–0369 are HDRs right after four
   single photos, which must not become their "sources".
6. **Pattern brackets** (no camera marking): research T5 → SUGGESTED stack.
7. **Panoramas**: research T6 → SUGGESTED stack (in-camera panorama results are COMPOSITE, rule 5).
   **Multi-row panoramas** (user request 2026-12-03): a run is split into rows where the camera
   tilts (a measured step across the pan axis, > `PANO_CROSS`) or turns back along it
   (≥ `PANO_ROW_TURN`). Neighbouring rows form one panorama when the tilt between them is measured
   (not uncertain), goes the same way at every row change, the rows overlap by ≥ `PANO_ROW_OVERLAP`
   and each row pans steadily over ≥ `PANO_SPAN` / 2 — e.g. left → right, tilt, right → left, or
   three rows. Panning back over the same strip without a tilt, rows that do not overlap, and rows
   whose tilt cannot be measured (rows overlapping by only a few percent) stay separate rows.
   Continuous drive does **not** exclude a panorama: frames of a burst whose content pans
   (`PANO_SPAN`, `PANO_DIRECTION`) form a panorama suggestion; frames already in a CAMERA bracket
   do not.
8. **Precedence**: CONFIRMED / USER stacks are kept; their members are not re-stacked. CAMERA
   beats SUGGESTED for the same items. A member set in `stack_dismissed` is never suggested again.
9. **Cover**: result (composite) / the "0 EV" frame of an exposure or ISO bracket = the frame
   whose exposure (EV incl. ISO) is the median of the bracket, earliest on a tie (Fujifilm shoots
   it first: 0, +, −…) / middle frame (others, earlier of two), unless the user set one.
10. **Groups**: no group boundary inside a stack; a group edit moving a member moves the stack.
11. **Determinism**: same inputs → same stacks; stable ids for unchanged member sets.

## Test obligations

User samples (opt-in when `testdata/` exists): HDR → two HDR items, no stack; merge → one stack of
5 (JPG cover + 4 RAFs, "Multiple exposure (light) · 4 frames"); regular → two plain items; mixed →
exactly the reference list in [quickstart.md](../quickstart.md) (21 stacks, 39 single photos).
Generated files for every row of [type-markings.md](type-markings.md); synthetic sequences for
pattern brackets, panoramas (shifted crops of a wide scene, feature 003 scene helpers), bursts
(never stacked), two back-to-back brackets, an interrupted bracket, two bodies interleaved.
