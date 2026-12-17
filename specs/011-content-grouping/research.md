# Research: Content-Aware Grouping (feature 011)

## C1. Which "new attribute" feeds grouping

**Decision**: The CLIP image vector of feature 010 (512-d, normalised, stored in
`item_description`), compared by cosine similarity between neighbouring photos and with the
group's first photo.

**Rationale**: It encodes *what* is shown, largely independent of framing, zoom and exposure,
which is exactly where the look descriptor (pHash, colour grid, histogram) fails: in the user's
labelled shoots, look similarity inside a series had a 10 % quantile of 0.56 while across series
boundaries the median was 0.55 (feature 003 validation), so the look alone cannot separate them.
The vector is already computed, cached by file signature and loaded with the folder; comparing
two vectors costs one dot product.

**Alternatives considered**:
- *Caption text* (word overlap): a lossy, wordy summary of the same content; "a close up of a rug"
  vs. "a close up of a carpet" differ in words for the same scene. Rejected for decisions (still
  used for names).
- *Detailed caption*: same objection, plus longer and slower to compare.
- *People and objects* (007): already used in rule 4b; unchanged.
- *A learned classifier on all signals*: needs far more labelled shoots than the two available.

## C2. Measurements on `testdata/mixed` (2026-12-16, provisional)

224 photos, 11 suggested groups (version 4 without subjects), all described (feature 010 cache).
Neighbouring photos in capture order, same day:

| Pairs | n | content p10 | content p50 | content p90 | look p50 | gap p50 |
|-------|---|------------|-------------|-------------|----------|---------|
| inside suggested groups | 213 | 0.957 | 0.988 | 0.995 | 0.95 | 0 s |
| at group boundaries | 10 | 0.627 | 0.797 | 0.954 | 0.58 | 34 s |

The content scale is compressed (unrelated indoor scenes still score 0.6–0.8): thresholds sit
high, around 0.93–0.95 for "same", ≤ 0.75 for "clear change". Three boundaries within 66 s have
content ≥ 0.94 with look 0.62–0.69 (rugs from other angles): exactly the case FR-002 joins.
The lowest in-group pairs (0.80–0.83) are frames where people entered a scene within one second:
the burst exception (look ≥ `S_CHANGE_LOOK` within `BURST_GAP`) must keep them together.
`testdata/mixed` has no labelled series and mostly one kind of subject, so these values are only
starting points (C4).

## C3. How the signal enters the rules (rule 4c)

**Decision**: Extend rule 4 the same way rule 4b does, with three bars:

- `C_SAME` (provisional 0.94): content similarity to the previous photo at or above which the look
  bar relaxes to `S_CONTENT_LOOK` (provisional 0.45) — the same scene in another framing;
- `C_ANCHOR` (provisional 0.88): content similarity to the group's first photo needed for that
  relaxed join (prevents chaining along a slow pan);
- `C_CHANGE` (provisional 0.75): at or below this, a clear change: join only within `BURST_GAP`
  with look ≥ `S_CHANGE_LOOK`.

The existing look anchor (`S_ANCHOR`) and `HARD_GAP` still apply to every join. A clear change from
either signal (4b or 4c) splits; a relaxation from either signal relaxes. Optional `C_GAP` (default
= `HARD_GAP`, i.e. off) lets a very strong content match join beyond `HARD_GAP`; the sweep decides
whether it earns its place.

**Rationale**: Same shape as rule 4b, which the report tool and the user already know; each bar
can be swept independently; with the content map absent the code path is exactly version 4
(FR-009, SC-004).

**Alternatives considered**: a weighted blend of look and content into one similarity (one bar,
but hides which signal decided and makes the report less useful); clustering a day's vectors
(ignores time order, which is the strongest signal on the user's shoots).

## C4. Calibration

**Decision**: Extend `tests/tools/grouping_report.py` with `--content`: it reads the cached
vectors (`item_description`, current `MODEL_ID`, matching signatures) read-only from the catalog,
reports corrections / wrong joins / kept-or-repairable for version 4 vs. version 5 and, with
`--sweep`, sweeps `C_SAME`, `C_ANCHOR`, `C_CHANGE`, `S_CONTENT_LOOK` and `C_GAP`. Photos without a
stored vector can be described by the tool itself (`--describe-cache <file>`, the cache kept
outside the repository and the photo folder).

Calibration shoot: **private shoot C** (about 1,000 JPEG+RAW pairs, grouped by hand by the user;
the truth is the user's grouping in LAICA's catalog, read read-only for that folder only). The
user allowed its use for calibration on the condition that nothing identifying it reaches git:
specs, tests, code, tool defaults and commit messages name it only "private shoot C" with counts
and metrics; reports and caches stay in a temporary folder. `testdata/mixed` is the regression
check. Chosen values and results go to `checklists/validation.md`.

**Rationale**: one shoot risks over-fitting to its style; the sweep prefers settings whose
neighbourhood is also good (a plateau, not a peak), and the thresholds are re-checked on further
shoots when the user provides them. Targets: SC-001 (≥ 25 % fewer corrections than version 4),
SC-002 (wrong joins ≤ 2 %).

## C5. When to recompute

**Decision**: `DescriptionsController` asks the window to regroup (`request_regroup`, debounced
`REGROUP_DELAY_MS`) when a day becomes fully described (all its photos outside user groups are in
the index or `unreadable`), and once when nothing is pending. `suggest()` receives the vectors only
for days that are complete (same availability rule as rule 4b).

**Rationale**: While idle, description batches land every few seconds; regrouping after every
batch would re-apply groups needlessly. A day is only refined once complete (FR-001), so earlier
regroups could not change anything.

## C6. Cost

`suggest()` already runs on a worker thread. Rule 4c adds two dot products of 512 floats per
neighbouring pair (≈ 2 µs each): 1,000 photos ≈ 4 ms (SC-003). The vectors are passed as a
mapping key → vector taken from `DescriptionIndex.vector_of` (no copy of the matrix needed; the
vectors are read-only numpy arrays, safe to share with the worker thread).

## C7. Calibration result (2026-12-16, private shoot C)

Private shoot C: 1,027 photos on 9 days, 55 series grouped by hand by the user. All photos have a
look descriptor and a content vector (16 described by the report itself). Rule 4b with the cached
subjects is on in both versions.

| | inside a series (952 pairs) | across a boundary (62 pairs) |
|---|---|---|
| content similarity | 10 % 0.87, 25 % 0.92, median 0.96 | median 0.69, 90 % 0.88 |
| look similarity (feature 003 shoots) | 10 % 0.56, median 0.77 | median 0.55, 90 % 0.64 |

Content separates the series far better than the look, but on a compressed scale: the
provisional bars from `testdata/mixed` (C2: "same" 0.94) were far too strict for real series
(25 % of neighbours inside a series are below 0.92).

| | wrong joins | kept / repairable | merges | splits | corrections | groups |
|---|---|---|---|---|---|---|
| version 4 | 1 (0.8 %) | 80.0 % | 74 | 1 | 75 | 128 |
| version 5, provisional (C3) | 2 (1.5 %) | 80.0 % | 79 | 2 | 81 | 132 |
| **version 5, chosen** | 2 (1.9 %) | 78.2 % | 55 | 2 | **57 (−24 %)** | 108 |
| version 5 + `C_KEEP` 0.90 | 4 (4.2 %) | 74.5 % | 45 | 4 | 49 (−35 %) | 96 |

Sweep: 2,100 settings (`C_SAME` 0.78–0.94, `C_ANCHOR` 0.65–0.85, `C_CHANGE` 0–0.70,
`S_CONTENT_LOOK` 0.40–0.65, `C_KEEP` off / 0.92 / 0.88; earlier 1,140 settings with `C_GAP` up to
600 s, which never helped). Best with wrong joins ≤ 2 %: `C_SAME` 0.80, `C_ANCHOR` 0.70,
`S_CONTENT_LOOK` 0.55; its neighbourhood (27 settings) needs 55–62 corrections (median 58), a
plateau rather than a peak. `C_CHANGE` made no difference between 0 and 0.60 on this shoot (its
boundaries are already split by time and look); 0.50 is kept for clear changes (US2), below the
boundary 10 % quantile (0.51).

Remaining errors:
- 2 wrong joins: one also in version 4 (inside a camera stack, which is never split), one a single
  photo 83 s after a series whose content matches it (0.92) — the user kept it apart.
- Splits inside series: neighbours with content below 0.80 (14), look below 0.55 (7), and about
  20 where rule 4b sees a "clear change of subject" because the object detector names the same
  subject differently from frame to frame, or finds nothing. `C_KEEP` (content vetoes such a change)
  removes most of them but doubles the wrong joins; it stays off until another shoot shows it
  pays (the user's call: fewer merges vs. more joins to undo).

Not met exactly: SC-001 asks for 25 % fewer corrections (24 % reached); SC-002's kept/repairable
87 % came from feature 003's shoots — on this shoot version 4 reaches 80.0 % and version 5 78.2 %.

## C8. Recalibration on three shoots (2026-12-16, private shoots C, D and E)

The user added two hand-grouped shoots of another style: private shoot D (276
photos, 1 day, 33 series) and private shoot E (64 photos, 1 day, 13 series). Together with C:
1,367 photos, 101 series.

With C7's values, D and E got 4 new wrong joins: there, different series share much of their
content (neighbours across a boundary at 0.83–0.87), so `C_SAME` 0.80 joined them.

| | inside a series (1,244 pairs) | across a boundary (108 pairs) |
|---|---|---|
| content similarity | 10 % 0.86, 25 % 0.91, median 0.95 | median 0.68, 90 % 0.85 |

Sweep (2,100 settings, all three shoots): best with wrong joins ≤ 2 % is `C_SAME` 0.90,
`C_ANCHOR` 0.85, `S_CONTENT_LOOK` 0.50, `C_CHANGE` 0.50. `C_KEEP` 0.88 gives the same result as
off at these bars, so it stays off.

| | version 4 corrections (wrong joins) | C7 values | **chosen** |
|---|---|---|---|
| private shoot C | 75 (1) | 57 (2) | 59 (3) |
| private shoot D | 66 (0) | 66 for D and E together | 46 (0) |
| private shoot E | 13 (1) | (3 + 2 wrong joins) | 9 (1) |
| **all** | 154 (2, 0.8 %) | 123 (7, 3.4 %) | **114 (4, 1.9 %), −26 %** |

Kept / repairable over all three: version 4 85.1 %, chosen 83.2 %. SC-001 (≥ 25 % fewer
corrections) and the wrong-join half of SC-002 (≤ 2 %) hold over the three shoots; on shoot C
alone the change is −21 % with 3 wrong joins (2.8 %).

## C9. Vectors first, sentences after (2026-12-16)

Rule 4c waits until every photo of a day has its content vector, but feature 010 computed the
vector together with the two sentences, which take most of the time. Measured on this Mac (one
core, 1024 px preview): vector 0.3 s + preview 0.26 s; sentences ≈ 2.7 s. On 6000 × 4000 photos:
vector pass 0.41 s per photo, full description 2.41 s (≈ 6×).

Decision: describe in two passes. First the vectors of all photos (`VECTOR_BATCH` 4 photos per
thread and job; while idle `idle_workers` threads with 50 MB per photo: 4 threads 0.2 s per photo),
stored as rows with `VECTOR_MODEL_ID`; then the sentences, which complete each row with
`MODEL_ID`. The selected photo still gets both at once. A day is regrouped when its vectors are
complete; group names wait until every member has its sentence.

Alternatives: one ONNX run over several photos — the exported image model has a fixed batch of 1
(its graph broadcasts with batch 1), so it would need a new export and a new download for every
user, for an uncertain CPU gain; threads give the parallelism instead. A smaller preview for the
vector (512 px) saved only 0.05 s and changed the vectors (cosine 0.998), so the calibrated
thresholds might shift; kept at 1024 px.
