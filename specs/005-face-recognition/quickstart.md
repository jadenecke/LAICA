# Quickstart: Validating Face Recognition and Person Search

**Feature**: [spec.md](spec.md) · **Plan**: [plan.md](plan.md)

## Prerequisites

- `.venv` with the new dependency: `.venv/bin/pip install -e ".[dev]"` (adds
  `opencv-python-headless`); the two models are in `src/laica/models/` (checksums in
  [contracts/licenses.md](contracts/licenses.md)).
- Optional, for accuracy and calibration: `testdata/people/` (not committed) — a few folders with
  the same people across shoots, ideally with glasses, profiles, children and group photos, and an
  expected-names list the user writes (`testdata/people/expected.json`: file → names).

## Automated checks

```sh
.venv/bin/ruff check . && .venv/bin/mypy src/laica/core && .venv/bin/pytest
.venv/bin/pytest -m samples tests/integration/test_people_samples.py   # with testdata/people
.venv/bin/pytest tests/perf -m perf                                     # P11 face analysis budget
```

Expected: all green; the shortcut contract matches
[contracts/keyboard-shortcuts.md](contracts/keyboard-shortcuts.md); the licence test confirms
every dependency and model is listed ([contracts/licenses.md](contracts/licenses.md)); the
deletion tests scan the raw database files ([contracts/privacy-and-deletion.md](contracts/privacy-and-deletion.md)).

## Hands-on scenarios

| # | Do | Expect |
|---|----|--------|
| Q1 | First folder after the update | The one-time explanation; nothing analysed before "Allow"; "Don't analyse faces" switches it off |
| Q2 | Open a shoot with three people | Sidebar People section: "Unnamed person 1–3" with sample faces and counts, the persons of the current photo highlighted; the gallery stays fluid meanwhile |
| Q3 | Shift+P, F2 on a cluster, type "Anna", Enter | Cluster named; library has Anna; Mod+Z undoes |
| Q4 | Merge two clusters (M), ignore a passer-by (Delete) | One person; the ignored faces disappear and stay ignored |
| Q5 | Enter on Anna; Shift+Enter on Ben | Only Anna's photos; then only photos with Anna and Ben; Esc clears |
| Q6 | Mod+F, type "be", Alt+Enter | Anna or Ben |
| Q7 | Open another shoot with Anna | Anna suggested (marked "?"); filter includes the suggestions; Y / Shift+Y confirm; "Not this person" removes and is remembered |
| Q8 | Large view, Shift+F | Face frames with names; click one to correct |
| Q9 | Mod+Shift+P | Library: persons with faces and folders; Enter on a folder opens it filtered to the person |
| Q10 | Delete Ben (library) | Confirmation says it cannot be undone; Ben gone everywhere; his faces reappear as unnamed after the next analysis |
| Q11 | People menu → Clear face data of this folder | That folder's faces gone; Anna still recognised elsewhere |
| Q12 | Library → Clear all people data | Report of what was removed; library empty; `people.sqlite3` newly created |
| Q13 | Settings: face recognition off; open a folder | No face analysis; People section says it is off |
| Q14 | Help → About | OpenCV, FFmpeg, YuNet, SFace listed with their licences |
