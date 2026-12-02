# Quickstart: Validating Image Type Recognition

**Feature**: [spec.md](spec.md) · **Plan**: [plan.md](plan.md)

## Prerequisites

- `.venv` set up (`.venv/bin/pip install -e ".[dev]"`).
- Optional: the user's samples in `testdata/` (HDR, merge, regular, mixed; not committed).

## Reference list: testdata/mixed (X-T5, 224 photos)

Expected result after opening the folder (SC-001; `tests/integration/test_user_samples.py`
checks exactly this). "Single" = not in a stack.

| Files | Expected |
|-------|----------|
| DSCF0363–0366 | 4 single plain photos |
| DSCF0367, 0368, 0369 | 3 single photos, type HDR · 3 frames (no stack) |
| DSCF0370–0383 | 14 single plain photos (CL burst) |
| DSCF0384–0399 | 16 single plain photos (CH burst) |
| DSCF0400–0408 | 1 exposure bracket (CAMERA), 9 frames, cover DSCF0400 |
| DSCF0409–0420 | 4 ISO brackets (CAMERA) of 3 frames, covers 0409, 0412, 0415, 0418 (median ISO) |
| DSCF0421–0438 | 6 film-simulation brackets (CAMERA) of 3 frames, middle-frame covers |
| DSCF0439–0447 | 3 white-balance brackets (CAMERA) of 3 frames |
| DSCF0448–0450 | 1 dynamic-range bracket (CAMERA), 3 frames |
| DSCF0451–0475, 0476–0501, 0502–0531, 0532–0542, 0543–0553 | 5 focus brackets (CAMERA) of 25, 26, 30, 11, 11 frames |
| DSCF0554–0584 | 1 panorama (SUGGESTED), 31 frames, shooting order |
| DSCF0585, 0586 | 2 single photos, type Panorama · 20 / 38 frames (in-camera, JPG only) |

Totals: 21 stacks with 185 frames, 39 single photos.

## Automated checks

```sh
.venv/bin/ruff check . && .venv/bin/mypy src/laica/core && .venv/bin/pytest
.venv/bin/pytest tests/integration/test_user_samples.py   # runs only when testdata/ exists
.venv/bin/pytest tests/perf -m perf                         # P10 stack recognition budget
```

Expected: all green; the shortcut contract test matches
[contracts/keyboard-shortcuts.md](contracts/keyboard-shortcuts.md); every row of
[contracts/type-markings.md](contracts/type-markings.md) has a generated-file test (SC-002).

## Hands-on scenarios

| # | Do | Expect |
|---|----|--------|
| Q1 | Open `testdata/HDR` | Two items with an "HDR" badge; sidebar "In-camera HDR · 3 frames" with the evidence; no stack |
| Q2 | Open `testdata/merge` | One stack tile, cover = DSCF9988.JPG, badge "MULTI", count 5; sidebar "Multiple exposure (light) · 4 frames" |
| Q3 | Open `testdata/regular` | Two plain photos, no badge, no stack (CH burst) |
| Q4 | On the merge stack press P, then Mod+Z | All 5 frames kept; undo restores all in one step |
| Q5 | Press E on the stack, X on one frame, E again | Frames appear in place; one rejected; closed tile shows 4 kept · 1 rejected |
| Q6 | Inside the stack select a RAF, Shift+E | It becomes the cover; undoable |
| Q7 | Select two plain photos, T; then Shift+U | A user stack forms; dissolving it restores two photos |
| Q8 | Open `testdata/mixed`, find DSCF0554–0584 | One suggested "PANO" stack in shooting order; Shift+K confirms, Shift+U dissolves and it is not suggested again on reopen |
| Q9 | In `testdata/mixed` check the list above | Every row as expected; the AE bracket's cover is DSCF0400 (0 EV, shot first) |
| Q10 | Mod+5 / Mod+6 / Mod+7 / Mod+8, Escape | Only composites / brackets / panoramas / plain photos; Escape clears |
| Q11 | Group gallery (G) on a group with a stack, press C | The stack is one candidate; X on it rejects all its frames |
| Q12 | Export a folder with a kept bracket | `<group>/Exposure bracket HH-MM-SS/` holds all its kept frames; overview lists the sub-folder |
| Q13 | Finalize with a rejected stack | Overview lists every frame's files |
| Q14 | Reopen the folder | Types, stacks, covers, confirmations and dismissals come back unchanged |
