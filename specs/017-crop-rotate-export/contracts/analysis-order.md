# Contract: duplicates first

## Order after a folder opens

1. Metadata pass (as today).
2. Duplicate hashes for **size candidates** (equal JPEG sizes) — analysis priority, no descriptors needed.
3. Descriptors (as today; parallel lanes allowed).
4. Duplicate hashes for **grid candidates** (needs descriptors).
5. When 2 and 4 have nothing pending (`DuplicatesController.done`): `start_analyses()` →
   panorama shifts, faces, subjects, quality, descriptions (their order as today).

With duplicate detection off (`rejects.duplicates` false or COPY in `rejects.off`), step 5 follows 3
directly and nothing is excluded.

## Exclusion

- `analysis_excluded()` = copies (`duplicates.copy_of` keys) whose suggestion is not taken back
  (`SuggestionState` DISMISSED with COPY). Originals are never excluded.
- Every analysis controller's `todo` skips excluded keys; panorama pairs with an excluded frame are
  skipped. Stored results of excluded photos stay and are shown.
- Re-run: when the excluded set loses keys (taken back, detection off, no longer a copy),
  `start_analyses()` runs again; when new duplicates appear later (e.g. after a rescan), queued
  jobs for them are not cancelled (they are cheap to finish), but no new ones start.
- The status task list shows "Checking for duplicates" before the other analysis tasks.
