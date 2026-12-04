# Contract: Subject and Object Rules (version 1)

`SUBJECTS_VERSION` = 1. Changing any value in §1–§2 bumps it, which means analysing again. §3 and
§4 are derived on every change and need no new analysis. The start values below are tuned by
`tests/tools/subject_report.py` on `testdata/subjects/` (research R11); the tuned values replace
them in this file.

## 1. Models and limits (`imaging/subject_models.py`, `core/subjects.py`)

| Constant | Value | Meaning |
|----------|-------|---------|
| `DETECT_SIZE` | 416 | YOLOX-tiny input (letterbox, pad 114, BGR 0–255) |
| `NMS_IOU` | 0.45 | Per-kind non-maximum suppression |
| `SHOW_CONFIDENCE` | 0.45 | Objects below this are neither stored, shown nor used (FR-002) |
| `MIN_OBJECT_WIDTH` | 0.03 | Narrower boxes (share of the photo width) are dropped |
| `MAX_OBJECTS` | 40 | Kept by confidence |
| `SALIENCY_SIZE` | 256 | U²-Net-p input (RGB, ImageNet mean / std); 224–320 allowed by calibration |
| `MASK_CELLS` | 32 × 32 | Stored mask resolution |
| `DNN_THREADS` | 2 | OpenCV threads inside a task |

The image is the oriented 1,600 px preview (as for the quality pass). For a pair, the JPEG or the
embedded preview is used; a stack is analysed by frame and shown per frame.

## 2. Main subject (R4)

1. Threshold the saliency map (normalised 0–1) at `SALIENT` 0.5. Keep the largest connected
   region plus every region at least half its size.
2. "No clear subject" if any of these hold:
   - the area is below `AREA_MIN` 0.01 or above `AREA_MAX` 0.60;
   - the contrast (mean inside − mean outside) is below `CONTRAST_MIN` 0.35;
   - more than `BORDER_MAX` 0.50 of the image border cells are inside the mask.
3. The subject's **name** is the kind of the shown object with the highest overlap. That object
   needs either ≥ 0.5 of its box inside the subject's box, or an IoU ≥ 0.4.
4. **Fallback**: if there is no clear salient subject but one shown object covers
   ≥ `OBJECT_SUBJECT_MIN` 0.08 of the photo and is ≥ 2× the area of the next one, that object
   becomes the subject (`from_object`; the mask is its box).

## 3. Rule 6b: "Subject out of focus" without a face (extends 006 rule 6)

The rule applies only when no face of at least `FACE_SEEN` (0.04) width exists. With faces,
rule 6 of feature 006 is unchanged.

**Candidate** (from the coarse 12 × 8 tiles, no extra work). All of the following must hold:
- the subject is clear and its box width is at least `subject_min_width`;
- the sharpest tile outside the subject's box reaches the photo's peak, which is at least
  `subject_peak_min`;
- the subject's own tiles — its **core**, the box shrunk by `SUBJECT_CORE` 0.2 per side, because the
  box's edge tiles mix in the background — stay at or below `subject_ratio` × peak and at or below
  `subject_max`.

**Confirmed** by `quality.subject_focus` on the subject's crop:
- the crop is the box plus a 10 % margin, at 2,400 px, using only the pixels inside the mask;
- the value is the 90th percentile of edge acuity;
- the photo is suggested when the subject focus ≤ `subject_soft`.

| Limit | Cautious | Normal |
|-------|----------|--------|
| `subject_min_width` | 0.10 | 0.08 |
| `subject_soft` | 0.30 | 0.35 |
| `subject_sharp` (FR-005) | 0.55 | 0.55 |

`subject_ratio`, `subject_peak_min` and `subject_max` are the 006 values.

**Sharp subject (FR-005)**: if the subject focus is ≥ `subject_sharp`, "Blurred" and "Subject out
of focus" are not suggested. For a photo with a clear subject, a "Blurred" hit waits until its
subject focus is known; focus is requested for these photos as well.

**Exempt**: focus brackets; NaN focus (too few edges), which means no judgement.

**Detail text**: "The subject (dog) is soft (focus 22 % of a focused edge, measured on the
subject); something else is in focus". "Show why" outlines that subject.

Dismissed photos ("not a reject") stay dismissed for this reason (006).

## 4. Rule 4b: grouping with subjects (extends 003 rule 4; clarification Q1 = C)

**Subject sign** of a unit (a stack uses its cover):
- `w[kind]` = Σ √(box area share) over the unit's shown objects of that kind;
- the main subject's name gets +1.0;
- persons come from faces (feature 005), each found face counting as one "person" box, when face
  recognition is on; otherwise from "person" objects;
- an unnamed clear subject adds the token `subject` with its mask.

**`subject_similarity(a, b)`**:
- the weighted Jaccard Σ min / Σ max over the kinds;
- if neither unit has a kind but both have an unnamed clear subject: the IoU of the 32 × 32 masks;
- otherwise `None` (unknown, so no effect).

| Threshold | Value | Meaning |
|-----------|-------|---------|
| `change_max` | 0.15 | Similarity at or below this means a **clear change** |
| `same_min` | 0.60 | Similarity at or above this means the **same subject** |
| `s_change_look` | 0.70 | Within `burst_gap`: a clear change splits only when the look similarity is below this |
| `s_same` | 0.60 | Above `burst_gap`: the same subject joins with this look similarity instead of `s_near` (0.75) |

For neighbouring photos `prev → it` in a refined day, with `dt` the time gap, `s` the look
similarity and `c` the subject similarity:

- `dt ≤ burst_gap`: they join as in rule 4, **unless** `c ≤ change_max` and `s < s_change_look`.
- `burst_gap < dt ≤ hard_gap`: they join as in rule 4, with `s_near` replaced by `s_same` when
  `c ≥ same_min`, **unless** `c ≤ change_max`.
- The anchor rule (`s ≥ s_anchor` to the group's first photo), the hard gap, stacks and user
  groups are unchanged.
- Rule 4b applies to a day only when every free unit of that day has subject results. While
  subjects are still analysing, today's grouping applies.

`GROUPING_VERSION` 4. **Guard (FR-009)**: if calibration cannot keep the number of wrong joins at
or below today's on every reference shoot, the shipped values are `change_max` = 0 and
`s_same` = `s_near`, which is today's behaviour.

## 5. Presence and filter

- The presence tokens of a unit are its person ids (005) plus `obj:<kind name>` for each shown
  object kind. For a closed stack, the tokens are the union over its frames.
- `PersonFilter` (ALL / ANY) combines them unchanged.
- The "person" object never yields a person id (FR-003).
