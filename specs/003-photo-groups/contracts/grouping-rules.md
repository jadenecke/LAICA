# Contract: Grouping Rules

> Version 5 (feature 011) adds rule 4c (content): see
> [specs/011-content-grouping/contracts/grouping-rules.md](../../011-content-grouping/contracts/grouping-rules.md).

What `core/grouping.py` and `core/similarity.py` guarantee. Thresholds are provisional until
calibrated on the reference set (SC-001); any change bumps `GROUPING_VERSION` (and
`DESCRIPTOR_VERSION` if descriptors change). Research: G1–G5.

> **Feature 012 (version 6)**: rule 0 comes before everything here: photos are partitioned by
> subfolder, and these rules apply inside each folder; see
> [012 folder-order](../../012-subfolders/contracts/folder-order.md).

## Inputs

- Items in the folder with capture time (fallback: file time, as feature 001), file name, and
  optionally a descriptor.
- The stored grouping (USER and SUGGESTED groups).

## Constants (version 2, calibrated 2026-12-02)

| Name | Value | Meaning |
|------|-------|---------|
| `BURST_GAP` | 10 s | Photos this close may join with the lower similarity bar |
| `HARD_GAP` | 120 s | A larger gap always starts a new group |
| `S_BURST` | 0.50 | Similarity to the previous photo needed within `BURST_GAP` |
| `S_NEAR` | 0.75 | Similarity to the previous photo needed above `BURST_GAP` |
| `S_ANCHOR` | 0.30 | Similarity to the group's first photo needed always |

Version 1 (2 s, 120 s, 0.70, 0.85, 0.70) was tuned on synthetic images and split real shoots
about five times too often. Version 2 comes from `tests/tools/grouping_report.py --sweep` on two
real shoots labelled by the user (340 photos, 47 series): corrections 167 → 66, wrong joins 1.8 %.
On those shoots time separated series far better than similarity (see validation.md); content
recognition is expected to improve this later.
| Weights | pHash 0.40, colour grid 0.35, histogram 0.25 | `similarity()` composition |

## Rules

1. **Order**: within a day, items are processed by (capture time, file name).
2. **Day**: the local calendar date of the capture time. A suggested group never spans two days.
3. **Time-only stage** (no descriptors yet for the day): *b* joins *a*'s group iff same day and
   Δt ≤ `BURST_GAP`.
4. **Refined stage** (all descriptors of the day known): *b* joins *a*'s group iff same day,
   Δt ≤ `HARD_GAP`, `sim(b, anchor) ≥ S_ANCHOR`, and (`Δt ≤ BURST_GAP` and `sim(a, b) ≥ S_BURST`
   or `sim(a, b) ≥ S_NEAR`). A photo without a descriptor (unreadable) is a single unless rule 3
   joins it.
5. **USER groups are fixed**: items in USER groups are never re-segmented; the run of non-USER
   items between them is segmented on its own (a USER group is a hard boundary). New items never
   join a USER group.
6. **Stable ids**: a SUGGESTED group whose member set is unchanged keeps its id; otherwise new ids.
7. **Never changes decisions**: grouping never alters marks, ratings or files.
8. **Determinism**: the same inputs give the same groups (no randomness; ties broken by file name).

## Similarity

`sim(a, b) = 0.40·(1 − hamming(phash_a, phash_b)/64) + 0.35·exp(−ΔE / 40) +
0.25·Σ min(hist_a, hist_b)`, where ΔE is the mean CIE76 colour difference of the 64 grid cells;
histograms normalised to sum 1. Symmetric; `sim(a, a) = 1`.

## Test obligations

- Synthetic fixtures (generated, no binaries): bursts with small shifts and noise → one group;
  a scene change within 1 s → split; same scene after 150 s → split; slow pan across a gradient
  → anchor stops chaining; two days → never joined; missing descriptors → time-only behaviour;
  USER groups survive `suggest()`; idempotence and determinism.
- Reference set evaluation (manual, before release): wrongly joined groups ≤ 2 %, series kept
  in one group or repairable with merges ≥ 80 % (SC-001). Results recorded in
  `checklists/validation.md`.
