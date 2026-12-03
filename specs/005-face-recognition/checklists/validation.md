# Validation: Face Recognition and Person Search

## Calibration data (T050, at the end)

Best: the user's own photos — a few folders of the same people across several shoots (glasses,
profiles, children, groups), with `testdata/people/expected.json` (file → names). Stays local,
never committed.

Public datasets for a first check (checked 2026-12-03; download and use **locally only**, never
commit, never ship — they show identifiable people):

| Dataset | Fit | Terms |
|---------|-----|-------|
| **PIPA** (People In Photo Albums; Zhang et al., CVPR 2015; ~60,000 face instances of ~2,000 people from Flickr albums) | **Closest match**: personal photo albums, the same people across many photos, profiles and non-frontal faces | Photos from Flickr under Creative Commons licences (each photo its own CC licence); no explicit licence for the annotations found. Berkeley stopped distributing it in 2020; the Max Planck Institute for Informatics still offers it. Verify the terms on the download page before use |
| **LFW** (Labeled Faces in the Wild) | Only for a rough threshold check on face pairs (mostly frontal news photos, not shoots) | The original licence is no longer published officially; it is reported to prohibit redistribution. Not recommended |

Rejected: datasets restricted to non-commercial research or withdrawn (e.g. CelebA, VGGFace2,
MS-Celeb-1M, WIDER FACE CC BY-NC-ND) — usable at most privately for a check, never in the project.

## Baseline (T001, 2026-12-03)

`pytest`: 828 passed, 2 skipped, 1 failed — `test_removal_isolation` flagged the first draft of
"clear all people data", which deleted the database file. Fixed by design: clear-all now deletes
all rows and rewrites the file with `VACUUM` (no old pages remain), so no module besides finalize
and export removes files.

## Implementation decisions (2026-12-03)

- **SFace int8** (9.9 MB) instead of fp32 (38.7 MB): model-card accuracy 99.32 % vs 99.40 %, a
  quarter of the size, faster; checksums in contracts/licenses.md.
- **CPU only for now**: OpenCV 5.1's new DNN engine does not support GPU targets yet; analysis
  measured at 83 ms per photo on one process (1,000 photos ≈ 1.5 min; budget 10 min).
- **Clusters by average linkage** (inside single-link components): one unclear face resembling
  two people cannot join their clusters; 1,200 faces in 28 ms.
- **Recompute off the GUI thread** above 500 faces (3,000 faces: 277 ms).
- **Library merge** spans all folders and is confirmed and not undoable (the undo history covers
  only the open folder); merging in the People list stays undoable.
- No real face photos in `testdata/`; detection is verified on images without faces and through
  the conversion logic; recognition with synthetic face descriptions. Real accuracy: T050.

## Final checks (T049, 2026-12-03)

- `ruff check .`: all checks passed; `mypy src/laica/core`: no issues.
- `pytest`: 900 passed, 2 skipped (opt-in), 12 deselected (perf). A first run had 3 UI failures,
  fixed: the declined-consent notice of the test fixtures overwrote other messages (it is now only
  shown after the real dialog), and the People list could take focus through the focus chain (now
  click or Shift+P only).
- `pytest tests/perf -m perf`: wheel-zoom drift 3.4 px fails as before (known since feature 002,
  on main). P6 (next photo at 100 %) measured 111 ms once in the full run, 73 and 90 ms alone
  (budget 100 ms) — close to its limit under load. 005-P11: faces 83 ms per photo (1,000 photos
  ≈ 83 s on one process), suggest + clusters for 3,000 faces 277 ms (computed off the GUI thread
  above 500 faces), person filter over 1,000 photos 0.3 ms. 003-P8 stall 8 ms.

## Open

- T050 calibration on real photos (the user's own or a locally downloaded PIPA) — see above.
- T051 hands-on walkthrough of quickstart.md Q1–Q14.
