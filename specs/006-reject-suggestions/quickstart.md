# Quickstart / Validation: Suggested Rejects (feature 006)

## Prerequisites

`.venv/bin/pip install -e ".[dev]"`; for V8–V9 the user's samples in `testdata/` (not committed).

## Automated

| Check | Command | Expected |
|-------|---------|----------|
| Rules on synthetic images (black, white, blurred, soft subject, accidental, stacks, dismissal) | `.venv/bin/pytest tests/unit/test_rejects.py tests/unit/test_quality.py` | pass |
| Catalog v4 migration, state storage | `.venv/bin/pytest tests/unit/test_session_store.py -k quality` | pass |
| Section, take back into the group, reject all + undo, duplicates per group, finalize line | `.venv/bin/pytest tests/ui/test_rejects.py` | pass |
| Keys | `.venv/bin/pytest tests/ui/test_shortcut_contract.py` | rows of [contracts/keyboard-shortcuts.md](contracts/keyboard-shortcuts.md) pass |
| Budget P12 (analysis does not slow browsing; 1,000 photos ≤ 5 min) | `.venv/bin/pytest tests/perf -m perf -k quality` | pass |
| Accuracy on labelled samples (SC-001, SC-002) | `.venv/bin/pytest -m samples -k rejects` with `testdata/rejects/expected.json` | ≥ 90 % of clear failures found, ≤ 3 % of kept photos suggested |

## By hand (V1–V9)

1. **V1** Open a folder with a lens-cap frame, a white frame and a shaken photo among sharp ones:
   they appear under "Suggested to remove" after the last group, each under its reason heading;
   nothing is marked rejected.
2. **V2** Keep culling while the analysis runs: browsing stays as fast as before.
3. **V3** `Mod+Shift+B` rejects all; they stay in the section shown as rejected; `Mod+Z` undoes.
4. **V4** Take a photo of a group back with `P`, a single with `D`: each reappears where it belongs
   (group / single); re-open the folder — not suggested again.
5. **V5** Merge two groups while a photo is in the section, then take it back: it appears in the
   merged group.
6. **V6** A night sky with stars, an HDR bracket, a panning shot with a sharp subject, a photo
   with a soft face in front of a sharp face further back, and a focus-and-recompose shot with the
   sharp person at the side are not suggested.
7. **V7** Large view on a "Subject out of focus" photo, `Shift+D`: the checked faces and the sharpest area are marked
   and the reason text is shown.
8. **V8** Right-click a burst group → "Suggest weaker duplicates in this group": softer frames get
   a tab and stay in the group; `Alt+Shift+X` rejects them; other groups are untouched.
9. **V9** Finalize with open suggestions: the overview says "N suggestions not decided yet" and they
   are not in the list of files to remove; `R` jumps to the section.
10. **V10** Large view on a portrait with a blurred background, `Shift+S`: the sharp eyes / hair are
   covered by the coloured mask, the background is not; zoom to 100 % and pan — the mask stays
   aligned; next photo — the mask follows; in the comparison view each cell shows its mask.
