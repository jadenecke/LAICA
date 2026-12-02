# Validation Record: Photo Groups, Comparison and Grouped Export

**Feature**: [../spec.md](../spec.md) · **Quickstart**: [../quickstart.md](../quickstart.md)

## Baseline (T001, branch `003-photo-groups`, before any code change)

| Check | Result |
|-------|--------|
| `ruff check .` | All checks passed |
| `mypy src/laica/core` | no issues in 12 source files |
| `pytest` | 348 passed, 1 skipped (real trash, opt-in), 7 perf deselected — 130 s |

## Automated checks (T059, 2026-11-30, macOS, Apple Silicon)

| Check | Result |
|-------|--------|
| `ruff check .` | All checks passed |
| `mypy src/laica/core` | no issues in 15 source files |
| `pytest` run 1 | 558 passed, 2 skipped (real trash, second volume: opt-in) — 356 s |
| `pytest` run 2 | 558 passed, 2 skipped — 364 s |

## Performance budgets (`pytest tests/perf -m perf`, 1,000 × 24 MP JPEG + DNG)

| Id | Budget | Measured | |
|----|--------|----------|-|
| 003-P7 | time-only groups shown ≤ 3 s after the metadata pass | 11 ms | ✅ |
| 003-P8 | descriptors + refined grouping ≤ 120 s; GUI stall ≤ 50 ms | 14.7 s; 19 ms | ✅ |
| 003-P9 | split / merge / move ≤ 100 ms (p95) | 25 / 25 / 37 ms | ✅ |
| 003-P9 | comparison slide / remove ≤ 100 ms (p95, previews loaded) | 27 / 34 ms | ✅ |
| P1 | first thumbnails ≤ 3 s | 0.45 s | ✅ |
| P2 / P3 / P4 | next item / key → mark / load stall | 36 ms / 14 ms / 20 ms | ✅ |
| P5 / P6 | zoom change / next at 100 % | 29 / 36 ms | ✅ |
| 001-P7 | fingerprint lookup ≤ 500 ms | 5 ms | ✅ |
| 002 SC-003 | wheel zoom update ≤ 100 ms, anchor drift ≤ 2 px | 21 ms, **3.4 px** | ❌ open |

The 002 wheel-zoom drift (3.4 px) also occurs on `main` without feature 003 (checked in a
separate worktree); feature 002 recorded 0.0 px before the information sidebar narrowed the large
view. Not caused by this feature; open item for a follow-up fix.

Performance work done here: group membership is written as a diff, the "Series n" index is
precomputed, and suggested groupings and grouping edits are saved through one ordered queue off
the GUI thread (folder loads wait for it).

## Grouping sample (T055)

`python -m tests.tools.make_sample_folder /tmp/laica-groups --groups` writes 48 photos in 3 s;
`groups.json` lists 15 groups (bursts 12, 6, 4; the same scene after 3 min as its own group; the
slow pan split into 5 + 5 by the anchor rule; 8 singles; a 5-photo burst on the second day).
`tests/unit/test_sample_groups.py` checks that the rules give exactly these groups.

## Open (T060: needs a hands-on session)

- Quickstart scenarios Q1–Q14 by hand on macOS (trackpad swipe/pinch in the comparison, real
  drag and drop, how subtle the bands look). All are covered by offscreen UI tests.
- ~~SC-001 on real shoots~~ done 2026-12-02 (section above). How it was done: open the shoot, let grouping finish,
  correct the groups until each is one series, close LAICA, run
  `python -m tests.tools.grouping_report /path/to/shoot` and record its output here: wrongly joined groups ≤ 2 %, series in one group
  or repairable by merges ≥ 80 %; tune `core/grouping.py` constants if needed (bump
  `GROUPING_VERSION`).
- Windows and Linux runs; export to a second volume (`LAICA_SECOND_VOLUME`), incl. FAT/exFAT.
- 002 SC-003 wheel-zoom anchor drift (see above).

## SC-001 on real shoots (2026-12-02)

Two shoots labelled by the user (grouped by hand in LAICA), checked with
`python -m tests.tools.grouping_report <shoot 1> <shoot 2> --sweep`:

| Shoot | Photos | User's series | v1 groups | v1 wrong joins | v1 kept/repairable |
|-------|--------|---------------|-----------|----------------|--------------------|
| Private sample shoot A | 276 | 34 | 182 | 0.0 % | 94.1 % |
| Private sample shoot B | 64 | 13 | 32 | 0.0 % | 100 % |

Neighbouring photos inside a series: similarity median 0.77 (10 %: 0.56), gap median 3 s (90 %:
20 s); across a series boundary: similarity median 0.55 (90 %: 0.64), gap median 71 s (10 %: 24 s).
Time separates the user's series much better than the descriptors do.

Chosen (version 2): `BURST_GAP` 10 s, `HARD_GAP` 120 s, `S_BURST` 0.50, `S_NEAR` 0.75, `S_ANCHOR`
0.30 → 104–109 groups for 47 series, wrong joins 1.8 % (≤ 2 % ✅), kept/repairable 87.2 % (≥ 80 %
✅), corrections still needed 66 (was 167). Not chosen: time alone within 10 s (61 corrections,
but joins different subjects shot seconds apart, against US1-2) and a 15 s window (39
corrections, wrong joins 3.8 %). The user closed the tuning here; content recognition is the next
lever.
