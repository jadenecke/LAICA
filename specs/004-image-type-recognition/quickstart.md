# Quickstart: Validating Image Type Recognition

**Feature**: [spec.md](spec.md) · **Plan**: [plan.md](plan.md)

## Prerequisites

- `.venv` set up (`.venv/bin/pip install -e ".[dev]"`).
- Optional: the user's samples in `testdata/` (HDR, merge, regular; not committed). More samples
  wanted: exposure bracket, focus bracket, ISO / film-simulation bracket, hand-held panorama.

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
| Q8 | Open a folder with a hand-held panorama | One suggested "PANO" stack in shooting order; Shift+K confirms, Shift+U dissolves and it is not suggested again on reopen |
| Q9 | Open a folder with an unmarked 3-frame ±1 EV bracket | Suggested exposure bracket, cover = 0 EV frame |
| Q10 | Mod+5 / Mod+6 / Mod+7 / Mod+8, Escape | Only composites / brackets / panoramas / plain photos; Escape clears |
| Q11 | Group gallery (G) on a group with a stack, press C | The stack is one candidate; X on it rejects all its frames |
| Q12 | Export a folder with a kept bracket | `<group>/Exposure bracket HH-MM-SS/` holds all its kept frames; overview lists the sub-folder |
| Q13 | Finalize with a rejected stack | Overview lists every frame's files |
| Q14 | Reopen the folder | Types, stacks, covers, confirmations and dismissals come back unchanged |
