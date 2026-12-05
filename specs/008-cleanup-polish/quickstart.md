# Quickstart / Validation: Cleanup and Polish (feature 008)

## Automated

| Check | Command | Expected |
|-------|---------|----------|
| Lint, whole-program types | `.venv/bin/ruff check .` · `.venv/bin/mypy` | 0 findings (SC-003) |
| Full suite, 10 runs | `for i in $(seq 10); do .venv/bin/pytest -q -p no:cacheprovider \|\| break; done` | 10 × pass (SC-001) |
| Finish with nothing rejected, export offer | `.venv/bin/pytest tests/ui/test_finalize.py -k finish` | pass |
| Status bar view / filter items and boxes | `.venv/bin/pytest tests/ui/test_status_items.py` | pass |
| Help and README keys exist | `.venv/bin/pytest tests/ui/test_help.py` | pass |
| Keys | `.venv/bin/pytest tests/ui/test_shortcut_contract.py` | rows of [contracts/keyboard-shortcuts.md](contracts/keyboard-shortcuts.md) pass |
| Speed budgets, 3 runs (analysis off) | `.venv/bin/pytest tests/perf -m perf` | all pass every run (SC-002) |
| Speed budgets with subjects | `LAICA_PERF_SUBJECTS=1 .venv/bin/pytest tests/perf -m perf` | recorded in checklists/validation.md |
| Window split | `wc -l src/laica/ui/main_window.py src/laica/ui/window/*.py` | no file above ~1,500 lines (SC-004) |

## By hand (W1–W6)

1. **W1**: In a folder with every photo kept, press `Mod+Enter`. You see "Nothing will be
   removed" and **Finish culling**. Press `Mod+Enter` again: "Culling finished — nothing removed",
   then "Export the kept photos now?". Enter opens the Export overview. No file was touched.
2. **W2**: The same with one photo rejected: Finalize shows the Trash overview as before.
3. **W3**: Set `Mod+2` and `Shift+3`. The status bar's filter item shows them. `Mod+Shift+K`
   opens the box; untick a chip and the gallery follows. `Escape` clears everything.
4. **W4**: `Plus` / `Minus` changes the thumbnail size shown in the view item. `Mod+Shift+V` opens
   the slider. In the large view the item shows the zoom.
5. **W5**: The sidebar shows only photo information. The histogram shows its quarter lines.
6. **W6**: Open a large folder, enter the large view at once, zoom to 100 % and press → a few
   times. The first steps are as fast as later ones.
