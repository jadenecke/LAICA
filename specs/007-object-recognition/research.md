# Research: Subjects and Objects (feature 007)

All timings below were measured on 2026-12-04 on the development machine: Apple silicon, 8 cores,
OpenCV 5.1.0 DNN on the CPU. The input was random arrays, plus a sanity run on `testdata/regular`
and `testdata/mixed` photos (nothing outside `testdata/`). The candidate model files were
downloaded into the scratch folder only.

## R1 — Object detector ("named objects")

**Decision**: **YOLOX-tiny**, the official ONNX export from Megvii (YOLOX release `0.1.1rc0`,
`yolox_tiny.onnx`).

- Licence: **Apache-2.0**, © 2021-2022 Megvii Inc.
- Size: 20.2 MB.
- Input: 416 × 416 letterboxed BGR, 0–255, pad value 114. Output (1, 3549, 85).
- COCO: mAP 32.8. There are 80 kinds (FR-002).

**Rationale**:
- It is permissive, small and fast. It took 81 ms on one thread and 26 ms on all threads.
- Its post-processing is simple: a grid decode plus `cv2.dnn.NMSBoxesBatched`.
- It is clearly better than the even smaller options on the objects that matter here (SC-003:
  clearly visible objects at least 10 % of the width).
- In the sanity run on test photos (mostly rug textures and a couch) it found a "couch" where
  there is one, and nothing in the textures.

**Alternatives considered**:

| Model | Licence | Time (1 thread) | Why not |
|-------|---------|-----------------|---------|
| NanoDet-Plus-m 416 (OpenCV zoo) | Apache-2.0 | 19 ms | Lower accuracy; more complex post-processing (distribution heads). **Kept as the fallback** if P13 fails. |
| YOLOX-nano 416 | Apache-2.0 | 21 ms | mAP 25.8: misses more mid-size objects |
| YOLOX-S 640 (OpenCV zoo) | Apache-2.0 | 321 ms | 4× slower for +7 mAP, mostly on small objects we do not need |
| Ultralytics YOLOv5 / v8 / v11, YOLOv6 / v7 / v9 | AGPL-3.0 / GPL-3.0 | — | Copyleft; excluded (spec assumptions, constitution licence check) |
| RT-DETR, DETR | Apache-2.0 | > 300 ms | Too slow on the CPU |
| MobileNet-SSD | Apache-2.0 / MIT | ~20 ms | Old, weak (mAP ≈ 22) |

## R2 — Main subject ("what is this photo about, and where?")

**Decision**: **U²-Net-p**, a salient object detection model by Qin et al. (Pattern Recognition
2020).

- Weights: Apache-2.0.
- ONNX export from the rembg project (`u2netp.onnx`, MIT, © 2020 Daniel Gatis), 4,574,861 bytes,
  SHA-256 `309c8469…4ddd8`. That hash matches independent mirrors.
- It runs at **256 × 256**: RGB normalised with the ImageNet mean and std. The output is a
  saliency map in 0–1.
- From the map, LAICA takes a coarse mask (32 × 32 bits) and the box around it.

**Rationale**:
- It is the only small (under 5 MB), permissive model that answers "what stands out, whatever it
  is". It was trained on DUTS, a salient-object dataset with no fixed classes, so it covers
  flowers, cups, buildings and sculptures (spec: subjects without a name).
- In the sanity run, the textured rugs gave salient areas of 0–6 % (no clear subject), which is
  the wanted "no clear subject" result.

**Alternatives considered**:
- U²-Net (full, 176 MB) and IS-Net (176 MB): too large.
- OpenCV spectral-residual saliency: it is in contrib only (not in the headless wheel) and too
  crude.
- Using the sharpest area as the subject: circular. It could never find a soft subject.
- The largest detected object: named kinds only; it misses flowers and buildings. It is still
  used to *name* the salient region (R4).
- MobileSAM: it needs a prompt (a point or box), is larger and is slower.

**Risk**: saliency models can prefer sharp regions, so a soft subject in front of a sharp
background may lose salience.

**Mitigations**:
- R4 prefers a large detected object that overlaps the salient region.
- Calibration (SC-001) measures how often this happens.

## R3 — Speed and scheduling

**Decision**:
- One new decode-pool task, `subject_batch_task`:
  - 4 photos per task, at `Priority.ANALYSIS`;
  - queued after the descriptors and the quality measurements;
  - its own scheduler kind `"subjects"` limited to **2** concurrent jobs.
- Each worker process loads the models lazily on first use.
- OpenCV DNN threads are set to 2 inside the task and restored afterwards.
- The image is the 1,600 px preview already used by the quality pass (draft decoding of the
  embedded JPEG).

**Rationale**:
- Single-thread cost per photo: preview about 40 ms, detector 81 ms, U²-Net-p at 256 px about
  300 ms (320 px: 468 ms; 224 px: 226 ms). That is about 0.42 s of CPU per photo.
- Two jobs with two threads each come to about 0.15–0.25 s of wall time per photo, so 1,000
  photos take about 2.5–4 min. That is within SC-004's 5 min, with half the cores left for
  browsing.
- Input size 256 is the default. The calibration may pick 224 if P13 is tight, or 320 if SC-001
  needs it (one constant).

**Alternatives considered**:
- Running inside `quality_batch_task`: it would hold up the sharpness measures that suggestions
  already wait for.
- One job: about 6 min for 1,000 photos, over budget.
- A thread pool in the GUI process: this breaks perf P4 (GIL).

### R3 update (2026-12-05): browsing first, GPU

Measured with the analysis running, browsing missed its budgets (validation.md). Changes:

- **One analysis process** (`decode_pool.analysis_pool`) for faces, quality, subjects and their
  focus checks, below normal OS priority (nice 15 / BELOW_NORMAL) with one thread per library;
  the scheduler's shared `"analysis"` lane runs one job at a time, focus checks first. The shared
  decode pool is left to previews, thumbnails, descriptors and panorama shifts.
- **GPU through ONNX Runtime** (`imaging/accelerator.py`, preference `ai.accelerator`):
  Core ML on macOS (dependency `onnxruntime`), DirectML / CUDA via optional extras. On an M2 the
  CPU time per photo drops from ~420 ms to ~95 ms (detector 91 → 8 ms, U²-Net-p 326 → 85 ms);
  results checked against the CPU once per process, CPU fallback on any error. U²-Net-p runs at
  its trained 320² on the GPU (ONNX Runtime needs it), at 256² on the CPU.
- **Order**: faces → subjects → sharpness / exposure (the suggestions judge the subject); while
  a photo's subject is not known, "Blurred" and "Subject out of focus" wait for it.
- OpenCV's OpenCL target was tried first: on Apple silicon it runs these layers on the CPU
  (CPU time = wall time), so it was dropped.

## R4 — Choosing the main subject

**Decision** (pure, `core/subjects.py`; full limits in
[contracts/subject-rules.md](contracts/subject-rules.md)):

1. Threshold the saliency map at 0.5. Take the largest connected region plus regions at least
   half its size.
2. **No clear subject** in any of these cases:
   - the area is under 1 % or over 60 % of the photo;
   - the contrast (mean saliency inside minus mean outside) is under 0.35;
   - the region is mostly the image border (a frame-filling background).
3. **Name**: the shown object whose box overlaps the region most (at least 50 % of the object's
   box inside the region's box, or IoU ≥ 0.4) gives the subject its name.
4. **Fallback**: with no clear salient subject, but one shown object covering ≥ 8 % of the photo
   that is clearly the largest (≥ 2× the next), that object is the subject. Its box is its mask.

**Rationale**: this covers named and unnamed subjects and stays cautious ("nothing is suggested on
weak evidence"). Busy scenes have no single dominant region, so they get no subject.

## R5 — "Subject out of focus" beyond faces (rule 6b, completes 006 T059)

**Decision**:
- **Faces keep priority**: the feature 006 rule is unchanged whenever a face of at least
  `FACE_SEEN` (4 % width) exists.
- Otherwise, with a clear main subject, the photo is a **candidate** when the coarse tiles inside
  the subject's box are soft, relative to the photo's sharpest tile **outside** the subject. This
  uses the same ratios as faces (`subject_ratio`, `subject_peak_min`).
- Candidates are **confirmed** by `quality.subject_focus`, measured on the subject itself:
  - the crop of the box (10 % margin) at `FACE_EDGE` 2400 px;
  - only pixels inside the mask (upscaled 32 × 32);
  - the 90th percentile of edge acuity, as with `face_focus`.
- The photo is suggested when the subject focus ≤ `subject_soft`:
  - start values: 0.30 cautious, 0.35 normal (the face values);
  - these are calibrated on `testdata/subjects/` (SC-001).
- **FR-005**: when the subject focus is ≥ `subject_sharp` (start 0.55), "Blurred" is not
  suggested.
- For photos with a clear subject, the "Blurred" hit waits for the subject focus. It is requested
  like a candidate's focus, so a photo never appears and then disappears.
- Focus brackets stay exempt (feature 006).

**Rationale**: this is the face-confirmed design that fixed the false alarms in 006, reused for
any subject. The measure, cache and request path already exist.

**Alternatives considered**:
- Judging from the coarse tiles alone: this caused the 40 false alarms seen in 006.
- Running the focus measure for every photo: it doubles the decode cost; only candidates need it.

## R6 — Groups that follow the subject (rule 4b; clarification Q1 = C)

**Decision**: each culling unit (the cover for a stack) gets a **subject sign**: weights per object
kind (the square root of each shown box's area share, summed per kind). The main subject's name
gets an extra weight of 1.0. Persons count from faces (feature 005) when face recognition is on,
otherwise from "person" objects.

- `subject_similarity(a, b)`:
  - the weighted Jaccard of the two signs;
  - when neither photo has a named thing but both have unnamed clear subjects, the IoU of their
    32 × 32 masks;
  - `None` when either photo has nothing known.
- **Clear change**: similarity ≤ `change_max` 0.15. **Same subject**: similarity ≥ `same_min`
  0.60.
- Rule 4 (look and time) gets two adjustments, in refined days only:
  - **within `burst_gap`**: a clear change splits when the look similarity `s < s_change_look`
    (0.70);
  - **above `burst_gap`** (up to `hard_gap`): a clear change always splits, and the same subject
    joins with `s ≥ s_same` (0.60) instead of `s_near` (0.75).
- The anchor rule (`s_anchor`) is unchanged. Stacks are never split (FR-012 of 004).
- A day uses the subject signal only once **all** its free photos have subject results, as the
  descriptors already work (no flicker while analysing).
- `GROUPING_VERSION` 4: stored suggested groups are recomputed once, and user groups stay.

**Rationale**:
- This follows the clarification exactly.
- Short bursts where the subject briefly leaves the frame have a high look similarity
  (≥ `s_burst`), so they stay together.
- Same-subject series with poses or angles (lower look similarity) can join above the burst gap.
- The values are calibrated with `tests/tools/grouping_report.py --subjects --sweep` (SC-002,
  FR-009). If they make things worse on any reference shoot, the subject signal ships with
  `change_max` 0 and `s_same` = `s_near`, which is identical to today.

**Alternatives considered**:
- Splitting always on a change (option A): it splits bursts.
- A learned combined distance: there is not enough labelled data, and it can't be explained.

## R7 — Storage (catalog schema v5)

**Decision**:
- `item_subjects(folder_path, base_key, signature, version, data BLOB)` holds the packed
  `SubjectInfo`:
  - version byte, flags, saliency contrast and area (f16), box (4 × f16), name index (u8);
  - the 32 × 32 mask as 128 bytes;
  - n objects × (kind u8, confidence f16, box 4 × f16).
  - A typical size is 150–250 bytes.
- `subject_focus(folder_path, base_key, signature, focus REAL)`.
- The migration v4 → v5 only creates the tables.
- Raw detections below the show limit are not stored. Changing the limits only needs a version
  bump and a re-analysis, which is cheap enough.

**Rationale**: the same pattern as `item_quality` and `face_focus`. The whole folder loads at once
(1,000 rows ≈ 200 KB).

## R8 — Find and filter by object

**Decision**:
- Presence per culling unit becomes *person ids ∪ `obj:<kind>` tokens*. For a closed stack it is
  the union over its frames.
- The existing `PersonFilter` (ALL / ANY) works on these tokens unchanged.
- `PersonFindDialog` lists objects present in the folder ("dog — 12 photos") after the matching
  persons.
- Filtering is an in-memory set test: under 5 ms per 1,000 photos (SC-005).

**Rationale**: FR-012 asks to combine "like the person filter"; reusing it means one filter, one
key and one chip.

## R9 — Display

**Decision**:
- The frames key (`people.frames`, Shift+F, now "Frames on / off: faces, subjects, objects")
  draws three layers in the large view:
  - face frames (unchanged);
  - object frames, thin, with a small label;
  - the main subject's outline, the contour of the upscaled mask, dashed, in theme colour
    `SUBJECT`.
- When frames are on and nothing is recognised, the note reads "Nothing recognised".
- The sidebar gets one line in its **Type** section ("what the photo is"):
  `Subject: dog · Objects: dog, 2 × person, bicycle`. An unnamed subject reads "Subject: (outlined)".
  (Implementation: the People section keeps its name, because it lists the whole folder's persons,
  not only this photo's.)
- "Show why" for 6b outlines the judged subject and states its focus.

## R10 — Switching off (FR-014)

**Decision**:
- The preference `subjects.enabled` defaults to on. It is shown in Settings and as the action
  `view.subjects_enabled` (no default key; it can be bound, like `view.faces_enabled`).
- Switched off:
  - no task is scheduled;
  - cached results are ignored;
  - rule 6b and rule 4b are inactive, so grouping and suggestions are identical to feature 006.
- Results are kept in the catalog (they are not personal data), so switching back on is instant.

## R11 — Calibration data

**Decision**: the user adds labelled samples into `testdata/subjects/` (never committed):

- non-person subjects: soft subject with a sharp background; sharp subject with a soft
  background; no subject;
- `expected.json` maps a stem to one of `"soft"`, `"sharp"` or `"none"`, plus optional
  `"objects"`.

Grouping uses the existing reference shoots of `grouping_report.py` plus at least one mixed-subject
event series.

`tests/tools/subject_report.py` prints SC-001, SC-003 and the group counts with and without
subjects (SC-002), and sweeps `subject_soft`, the input size and `change_max`.

**Note**: today's `testdata/` holds no non-person subject series (the sanity sample showed rug
textures and a couch). Calibration tasks are blocked until the user adds them.
