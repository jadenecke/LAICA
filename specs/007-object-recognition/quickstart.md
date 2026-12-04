# Quickstart / Validation: Subjects and Objects (feature 007)

## Prerequisites

- Run `.venv/bin/pip install -e ".[dev]"`.
- The two model files must be in `src/laica/models/` ([contracts/licenses.md](contracts/licenses.md)).
- For the sample checks, the user's labelled samples in `testdata/subjects/` (not committed).

## Automated

| Check | Command | Expected |
|-------|---------|----------|
| Main subject choice, limits, packing, similarity, tokens | `.venv/bin/pytest tests/unit/test_subjects.py` | pass |
| Rule 6b (soft / sharp subject, faces first, waits for focus) | `.venv/bin/pytest tests/unit/test_rejects.py -k subject` | pass |
| Rule 4b (clear change within / above the burst gap, same subject, user groups untouched, unchanged when off) | `.venv/bin/pytest tests/unit/test_grouping.py -k subject` | pass |
| Catalog v5 migration | `.venv/bin/pytest tests/unit/test_store_migration_v5.py` | pass |
| Models load, SHA-256, output shapes on synthetic images | `.venv/bin/pytest tests/unit/test_subject_models.py` | pass |
| Licence overview | `.venv/bin/pytest tests/unit/test_licenses.py` | pass |
| Frames, sidebar line, find / filter by object, switch off | `.venv/bin/pytest tests/ui/test_subjects.py` | pass |
| Keys | `.venv/bin/pytest tests/ui/test_shortcut_contract.py` | rows of [contracts/keyboard-shortcuts.md](contracts/keyboard-shortcuts.md) pass |
| Budget P13 (1,000 photos ≤ 5 min; browsing budgets unchanged during analysis) | `.venv/bin/pytest tests/perf -m perf -k subjects` | pass |
| Accuracy on samples (SC-001, SC-003) | `.venv/bin/python -m tests.tools.subject_report testdata/subjects --expect testdata/subjects/expected.json` | ≥ 80 % soft subjects found; ≤ 3 % sharp suggested; ≥ 85 % objects found; < 5 % photos with a wrong object |
| Grouping (SC-002, FR-009) | `.venv/bin/python -m tests.tools.grouping_report <reference shoots> --subjects` | ≥ 20 % fewer merges + splits; wrong joins ≤ without subjects |

## By hand (V1–V8)

1. **V1**: Open a folder with a flower or dog series. The status bar shows "Subjects" progress.
   Browsing stays as fast as before.
2. **V2**: A photo whose flower is soft with a sharp background appears under "Subject out of
   focus". In the large view, `Shift+D` outlines the flower and states its focus. A photo with a
   sharp flower on a soft background is not suggested, neither as "Blurred" nor as "Subject out of
   focus".
3. **V3**: A landscape or texture photo shows "Nothing recognised" or no subject, and gets no
   focus suggestion.
4. **V4**: In the large view, `Shift+F` shows face frames, a dashed subject outline and labelled
   object frames. Zoom to 100 % and pan: they stay aligned.
5. **V5**: The sidebar "In this photo" section shows "Subject: dog · Objects: dog, 2 × person,
   bicycle".
6. **V6**: Press `Mod+F` and type "do": "dog — n photos" is offered. Enter filters.
   `Shift+Enter` on a person narrows the filter. `Mod+9` toggles the filter. A closed stack with a
   dog in one frame shows once.
7. **V7**: An event series alternates between speaker and audience at intervals of about 20 s:
   they become separate groups. A burst of the same subject stays one group. A group you merged
   or renamed earlier is unchanged.
8. **V8**: Switch "Recognise subjects and objects" off in Settings. No further analysis runs, and
   groups and suggestions match feature 006. Switch it on again: the results show at once from
   the cache.
