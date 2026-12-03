# Contract: Suggestion Rules (version 2, provisional until calibrated)

Pure rules in `src/laica/core/rejects.py` (mypy strict, no Qt). Inputs: the photo's
QualityMeasure ([data-model.md](../data-model.md)), its stack role (feature 004), its faces and
eye states (feature 005, only when face recognition is on), the user's decision
and SuggestionState, the level and the reason switches.

## Constants

| Name | Cautious (default) | Normal | Meaning |
|------|--------------------|--------|---------|
| `QUALITY_EDGE` | 1600 px | | Long edge of the analysed preview |
| `GRID` | 12 × 8 | | Sharpness tiles |
| `BLACK_P99` | ≤ 0.05 | ≤ 0.08 | 99th luminance percentile (0–1) of a black frame |
| `BLACK_SHARE` | ≥ 0.98 | ≥ 0.95 | share of near-black pixels (≤ 6/255) |
| `WHITE_P01` / `WHITE_SHARE` | ≥ 0.95 / ≥ 0.98 | ≥ 0.92 / ≥ 0.95 | mirror of black |
| `BLUR_PEAK` | ≤ 0.15 | ≤ 0.22 | `sharp_peak` relative to `SHARP_REF` (a typical sharp photo = 1.0) |
| `SUBJECT_RATIO` | ≤ 0.25 | ≤ 0.35 | sharpness of the *sharpest* usable face / `sharp_peak` for "Subject out of focus" |
| `SUBJECT_PEAK_MIN` | ≥ 0.50 | ≥ 0.40 | `sharp_peak` must be clearly sharp (something else is in focus) |
| `FACE_MIN_WIDTH` | 0.04 | 0.04 | faces narrower (share of image width) are not used |
| `DARK_SHARE` / `BRIGHT_SHARE` | ≥ 0.70 / ≥ 0.50 | ≥ 0.60 / ≥ 0.40 | "Badly exposed" |
| `ACCIDENTAL_STD` / `ACCIDENTAL_DETAIL` | ≤ 0.04 / ≤ 0.05 | ≤ 0.06 / ≤ 0.08 | low contrast and almost no edges, and blurred |
| `EYES_CLOSED` | ≥ 0.90 | ≥ 0.80 | per face, both eyes; every face ≥ `FACE_MIN_WIDTH` |
| `DUP_SIM` / `DUP_GAP` / `DUP_RATIO` | ≥ 0.92 / ≤ 2 s / ≤ 0.60 | ≥ 0.90 / ≤ 3 s / ≤ 0.70 | weaker near-duplicate |
| `SHARP_REF` | 0.08 | | tile score of a typical sharp photo at `QUALITY_EDGE`; set on 233 of the user's samples (2026-12-03: failed frames ≤ 0.17, a sharp night shot 0.26, typical photos ≥ 0.5) |

All values are provisional (calibration task at the end of feature 006, SC-001 / SC-002). A change
of the measurements bumps `QUALITY_VERSION`; a change of limits does not (reasons are derived).

## Rules

1. **Never suggest** a photo the user marked keep or reject without a suggestion (FR-002), a missing
   or unreadable photo, or — level `off` — anything.
2. **Unit**: a JPG+RAW pair is one photo; a closed stack is one unit judged by its *best* frame
   (highest `sharp_peak`, exposure nearest the middle); a suggestion of a closed stack covers all
   frames and is taken back as one.
3. **Stacks**: `EXPOSURE`, `BLACK`, `WHITE` are never applied to single frames of a bracket / HDR
   stack; `ACCIDENTAL` never to frames of a panorama stack (FR-005).
4. **BLACK**: p99 ≤ `BLACK_P99` and black share ≥ `BLACK_SHARE`. **WHITE** mirrored.
5. **BLURRED**: `sharp_peak` ≤ `BLUR_PEAK` and no face tile is sharper than `BLUR_PEAK`.
6. **SUBJECT_SOFT**: at least one usable face (≥ `FACE_MIN_WIDTH`); a face's sharpness is the
   **maximum** of the tiles its box covers (eyes in focus suffice); the **sharpest** usable face
   ≤ `SUBJECT_RATIO` × `sharp_peak` (so one sharp face anywhere — also a smaller one behind a soft
   foreground face — keeps the photo out), and `sharp_peak` ≥ `SUBJECT_PEAK_MIN`. The camera's
   focus point is never used (focus-and-recompose). Not combined with BLURRED (BLURRED wins).
7. **EXPOSURE**: dark share ≥ `DARK_SHARE` or bright share ≥ `BRIGHT_SHARE`, and not BLACK / WHITE.
8. **ACCIDENTAL**: luminance std ≤ `ACCIDENTAL_STD`, detail ≤ `ACCIDENTAL_DETAIL` and BLURRED would
   apply; listed instead of BLURRED.
9. **EYES_CLOSED** (not active: no licensed eye-state model, research R6 result): face recognition on; ≥ 1 face ≥ `FACE_MIN_WIDTH`; every such face has
   `eyes_closed` ≥ `EYES_CLOSED`; faces without a measurement → not suggested.
10. **DUPLICATE** (only in groups with the switch on): research R7; never the reference, never a
    photo marked keep; shown as a tab in the group, never in the section.
11. **Strength** of a hit = how far past the limit (0 at the limit, 1 at an extreme); the section
    shows reasons, the large view shows the detail text ("Nothing is sharp: sharpest area 9 % of a
    typical photo", "Face soft (18 %), background sharp").
12. **Dismissed**: a `DISMISSED` state suppresses the reasons it lists for the same signature;
    `CONFIRMED` keeps the photo in the section shown as rejected while its mark is reject.
13. **Determinism**: same inputs → same suggestions and the same order (reason order, then capture
    time, then key).

## Version 2 (2026-12-03, user feedback)

- **Sharpness is edge acuity** (`QUALITY_VERSION` 2, research R2b): the slope of each clear edge at a
  fine scale divided by its slope after more blurring; a focused edge ≈ `R_SHARP` (2.6, typical
  sharp photos of the user's samples), an out-of-focus edge ≈ 1. Independent of brightness and
  contrast. The edge threshold follows the photo's grain (4 × the slope of its flattest tenth,
  0.003–0.02) and the grain's typical fine slope (× 1.5) is taken out, so high-ISO noise neither
  lowers nor raises the result. Edges next to bright lights on a dark background (≥ 0.80 next to
  ≤ 0.12 within ~6 px: bokeh discs, lamps, stars) and blown highlights (≥ 0.97) are ignored. A
  tile (12 × 8) is judged with ≥ 150 edge pixels and ≥ 2 % of its area, by the 70th percentile of
  its ratios; a tile with contrast but no edge scores 0, a flat tile is unknown (NaN).
- **BLURRED** limits: `peak` ≤ 0.30 (cautious) / 0.45 (normal), only with ≥ 15 % / 10 % of tiles
  with structure (a dark scene of lights cannot be judged) and < 40 % blown out.
  **SUBJECT_SOFT**: `sharp_peak` ≥ 0.80 / 0.70, sharpest face ≤ 0.30 / 0.40 × `peak`.
- **EXPOSURE** judges the bright end, not the dark share (night shots are mostly black on purpose):
  underexposed when even the 99th percentile is ≤ 0.12 / 0.20; overexposed when ≥ 55 % / 45 % is
  blown out **and** even the 1st percentile is ≥ 0.35 / 0.25 (no dark detail left).

## Subject out of focus, confirmed on the faces (2026-12-04, user feedback: "too often")

- The coarse tiles only make a photo a **candidate** (faces ≥ 8 % / 6 % of the width; the
  sharpest face tile ≤ 0.20 / 0.30 × `peak` and ≤ 0.25 / 0.30; `peak` ≥ 0.80 / 0.70; every face
  ≥ 4 % wide counts for "a sharp face keeps the photo").
- A candidate is then **measured on the faces themselves** (`quality.face_focus`: each face box
  + 10 %, preview at `FACE_EDGE` 2400 px, 90th percentile of the edge acuity, a focused face ≈ 1),
  in the background, cached in the catalog (`face_focus`). It is suggested only when the sharpest
  face's own focus is ≤ `face_soft` 0.30 / 0.35. Until measured, nothing is suggested.
- The subject is always a found face (feature 005); photos without faces are judged only as
  "Blurred". "Show why" (Shift+D) labels each face with its measured focus.
- On a private sample set (about 630 photos): 40 suggestions before → 2 (cautious) / 4 (normal), all
  checked by eye as soft faces.
