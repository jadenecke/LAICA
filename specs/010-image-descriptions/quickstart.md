# Quickstart: Image Descriptions (feature 010)

Validation on a **copy** of `testdata/mixed` only.

```bash
cp -R testdata/mixed "$TMPDIR/laica-010"
.venv/bin/python -m laica "$TMPDIR/laica-010"
```

| # | Do | Expect |
|---|----|--------|
| D1 | Open the folder, wait for "Describing" to finish in the background-work box (Mod+Shift+J) | Browsing stays smooth; the box counts the photos described — faster while you don't touch LAICA (up to 80 % of the cores, and no more than half of the free memory), one photo at a time while you browse |
| D2 | Select photos, look at the sidebar | A detailed description (two or three sentences) each, styled as a suggestion; for a photo not ready: "Describing…", then the description within ~3 s. A folder described before this change is described again once (new catalog column) |
| D3 | Mod+F, type a word for content you know is there, Enter | Only matching photos, best first; chip with the count; Escape brings all back, selection kept |
| D4 | Search "photo" or a word for content that is not there | "No photos match …", gallery unchanged |
| D5 | Click a word in the sidebar sentence; then Alt+D | A search for the word; then for the whole sentence |
| D6 | Select a photo, Alt+S | That photo first, then the same scene's frames (also from other groups) |
| D7 | Look at group names in the gallery and the group gallery | Content names ("Woman on a beach"), each name only once in the folder: same names get a telling word ("Rug on a wooden floor · checkered") or the start time; renamed groups keep your name; Settings ▸ AI and people ▸ content names off → date/time names |
| D8 | Settings ▸ "Describe photos" off | No sentence, no text search ("Describing photos is off"), date/time names; on again → results come back from the cache |
| D9 | Start LAICA without the large model files (e.g. a fresh clone), describing on | It asks once: Download / Not now / Don't ask again. Download → background-work box counts MB down, then "Description models installed" and the photos get described; "Don't ask again" → no question at the next start, Settings ▸ AI and people still offers "Download models…" |

Automated:

```bash
.venv/bin/pytest -q                                 # all, models skipped without files
.venv/bin/pytest -q -m models tests/models          # wrappers, with the bundled files
.venv/bin/pytest -q -m perf tests/perf              # P15
.venv/bin/python -m tests.tools.description_report testdata/mixed   # calibration (testdata only)
```
