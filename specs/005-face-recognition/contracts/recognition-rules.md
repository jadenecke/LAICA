# Contract: Face Finding, Clusters and Recognition

What `core/faces.py` (pure) and `decode_pool.face_batch_task` guarantee (research F3–F6).
Constants are provisional until calibrated on the user's samples; any change bumps
`FACES_VERSION` (stored per folder, triggers re-recognition, never re-detection).

## Constants (version 1)

| Name | Value | Meaning |
|------|-------|---------|
| `DETECT_EDGE` | 1,280 px | Longest edge of the preview faces are found in |
| `MIN_FACE_PX` | 24 px | Smaller faces (in that preview) are dropped |
| `MIN_SCORE` | 0.85 | Detection confidence below this is dropped |
| `MAX_FACES` | 40 | Per photo, largest first |
| `CLUSTER_SIM` | 0.30 | Average cosine similarity at which two groups of unnamed faces join (calibrated 2026-12-03 on a private sample set of labelled faces; 0.45 split people into ~2.5× as many pieces) |
| `CLUSTER_MEAN` | 0.30 | A cluster whose members are on average less alike is split (no chaining) |
| `MATCH_SIM` | 0.50 | Minimum similarity to a person's best example face for a suggestion |
| `MATCH_MARGIN` | 0.08 | Required lead over the next-best person |
| `EXAMPLES_MAX` | 20 | Example faces per person used for recognition (`LAICA_FACE_EXAMPLES=n` overrides it for calibration). **Temporary (T050):** while `EXAMPLES_STORE_ALL` is on, every named / confirmed face is stored as an example and recognition uses `EXAMPLES_MAX` of them; switched off before the release |

## Rules

1. **Finding** runs only when `faces.enabled` and consent is `given`, after the folder's
   descriptors, at `Priority.ANALYSIS`, cancellable, per item once (a JPG+RAW pair once; each
   stack frame); cached by item signature; never writes into photo folders.
2. **Clusters** are computed for UNNAMED faces of the open folder only, by average linkage; two
   faces of the same photo are never in one cluster (one person is not twice in one photo — this
   keeps look-alikes apart at the lower `CLUSTER_SIM`); deterministic numbering by
   first appearance in gallery order; a one-face cluster is listed under "Other faces".
   2a. **Clusters join the library** (change request 2026-12-03): once the folder's analysis has
   finished, every cluster of two or more faces becomes a library person named "Unnamed person N"
   (N continues after the highest placeholder number in the library); its faces become NAMED, its
   examples are chosen as in rule 4, so it is recognised in other folders. Automatic, so not in the
   undo history; while the analysis runs, clusters show as "New face group n". Renaming such a
   person to an existing name merges it into that person (its faces in other folders follow).
   Ignoring all faces of a placeholder-named person that has no faces in other folders removes it
   from the library in the same undoable step ("Forget these faces"); a person the user named stays.
3. **Recognition** compares UNNAMED faces with every person's example faces; suggests P only if
   `sim ≥ MATCH_SIM` and `sim − second_best ≥ MATCH_MARGIN` and no Rejection (face, P) exists.
   NAMED / CONFIRMED / IGNORED faces are never changed by recognition.
4. **Examples**: after a face becomes NAMED or CONFIRMED for P, P's examples are re-chosen by
   farthest-point selection (≤ `EXAMPLES_MAX`); only vectors and the capture year are stored.
5. **Counting**: a person appears in a photo when one of its faces is NAMED, CONFIRMED or
   SUGGESTED as that person; a stack (feature 004) or group (feature 003) contains the person when
   any frame does; counts count each stack once.
6. **Determinism**: same faces and persons → same clusters and suggestions.

## Test obligations

Generated faces are not realistic enough for recognition; tests use (a) the detector on synthetic
images only for "no crash / no faces", (b) **synthetic vectors** for clustering, matching,
margins, rejections and examples, (c) opt-in real photos in `testdata/people/` (not committed;
the user adds them) for SC-002 accuracy and threshold calibration, with an expected list like
feature 004's reference list.
