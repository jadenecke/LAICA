# Contract: Privacy and Deletion of People Data

Faces are biometric data. These rules are binding for every code path (constitution Principle I,
spec FR-013–FR-019, clarifications).

1. **Local only**: face data is stored only in `people.sqlite3` in LAICA's per-user data directory
   (`platformdirs` user data dir). Never in photo folders, never in the culling catalog, never in
   logs, never transmitted. The models are bundled; no network access is needed or made.
2. **Asked once**: no photo is analysed for faces before the one-time explanation is confirmed
   (`faces.consent = given`). Declining sets `faces.enabled = false`.
3. **Off means off**: with `faces.enabled = false`, no face is detected, described, matched or
   stored; existing data stays until the user deletes it (the settings say so and offer "Clear all
   people data").
4. **Delete person**: removes the person, its example faces, its rejections and every folder face
   linked to it (vector and crop), with `secure_delete` and a WAL `TRUNCATE` checkpoint. Not
   undoable; the confirmation lists the number of folders and faces and says so.
5. **Clear folder face data**: removes every face (vector and crop) and the analysis record of the
   open folder the same way; persons and their example faces stay.
6. **Clear all people data**: deletes every row, rewrites `people.sqlite3` with `VACUUM` (no old
   page survives) and truncates the WAL; reports what was removed. Not undoable. (The file is not
   removed: only finalize and export may remove files.)
7. **No hidden copies**: face crops are never written to the thumbnail cache; in-memory caches
   and the undo history drop removed data at once.
8. **Logs**: log lines never contain names, vectors or crops (counts only).

## Test obligations (SC-005)

- After delete person: no row and no byte sequence of the person's name, vectors or crops remain
  in `people.sqlite3`, `-wal` or `-shm` (scan the raw files).
- After clear all: no old content in the three files, the library is empty, folders show no
  names.
- No face data in `sessions.sqlite3`, the thumbnail cache or the photo folders (scan).
- With faces disabled or consent not given: opening a folder runs no face task.
