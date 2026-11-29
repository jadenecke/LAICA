# Contract: Session Store Schema

The store is one SQLite database at `<app_data_dir>/sessions.sqlite3`, opened in WAL mode with
`synchronous=NORMAL`. It holds the application's own catalog of culling state. Nothing is written
to the user's photo folders (constitution Principle III).

```sql
PRAGMA user_version = 1;   -- schema version; migrations bump it

CREATE TABLE folder_session (
    folder_path        TEXT PRIMARY KEY,        -- normalised absolute path
    sort_order         TEXT NOT NULL DEFAULT 'CAPTURE_TIME'
                       CHECK (sort_order IN ('CAPTURE_TIME','FILE_NAME')),
    last_selected_key  TEXT,
    restore_decision   TEXT NOT NULL DEFAULT 'NONE'
                       CHECK (restore_decision IN ('NONE','RESTORED','DECLINED')),
    restored_from      TEXT,                    -- earlier folder_path, informational
    opened_at          TEXT NOT NULL,           -- ISO 8601 UTC
    updated_at         TEXT NOT NULL
);

CREATE TABLE item (
    folder_path   TEXT NOT NULL REFERENCES folder_session(folder_path) ON DELETE CASCADE,
    base_key      TEXT NOT NULL,                -- lower-cased base name
    mark          TEXT NOT NULL DEFAULT 'NONE' CHECK (mark IN ('NONE','KEEP','REJECT')),
    rating        INTEGER NOT NULL DEFAULT 0 CHECK (rating BETWEEN 0 AND 5),
    capture_time  TEXT,                         -- ISO 8601 incl. sub-seconds, cached metadata
    capture_time_is_fallback INTEGER NOT NULL DEFAULT 0,
    orientation   INTEGER NOT NULL DEFAULT 1,
    full_width    INTEGER,
    full_height   INTEGER,
    fingerprint   TEXT,                         -- SHA-256 hex (research R16); NULL until metadata read
    fingerprint_is_fallback INTEGER NOT NULL DEFAULT 0,
    fallback_size INTEGER,                      -- size of largest image file, for fallback matching
    missing       INTEGER NOT NULL DEFAULT 0,   -- 1 = not on disk at the last open; pruned next open
    PRIMARY KEY (folder_path, base_key)
);

CREATE INDEX item_fingerprint ON item(fingerprint);

CREATE TABLE item_file (
    folder_path  TEXT NOT NULL,
    base_key     TEXT NOT NULL,
    name         TEXT NOT NULL,                 -- original-case file name
    role         TEXT NOT NULL CHECK (role IN ('JPEG','RAW','SIDECAR')),
    sidecar_of   TEXT,                          -- image file name a sidecar is tied to; NULL = shared
    size_bytes   INTEGER NOT NULL,
    mtime_ns     INTEGER NOT NULL,
    PRIMARY KEY (folder_path, name),
    FOREIGN KEY (folder_path, base_key) REFERENCES item(folder_path, base_key) ON DELETE CASCADE
);

CREATE TABLE preference (
    key    TEXT PRIMARY KEY,                    -- 'thumbnail_size', 'auto_advance', 'full_raw_zoom'
    value  TEXT NOT NULL
);
```

**Reconciliation on open**:
- Items found by the scan but not in the store are inserted as `NONE` with rating 0.
- Items in the store but no longer on disk are kept for this session only, flagged as missing in
  the UI (`missing = 1`), and pruned the next time the folder is opened. An item that reappears
  on disk before then has its flag cleared.
- File size and modification time are refreshed from the scan. If they changed, the cached
  metadata and fingerprint are cleared and read again.

**Moved-folder lookup** (`find_session_match`, research R16):

```sql
SELECT folder_path, COUNT(*) AS hits
FROM item
WHERE fingerprint IN (/* fingerprints of the new folder */) AND folder_path <> :new_folder
GROUP BY folder_path
ORDER BY hits DESC;
```

The top candidates are then checked exactly with `match_items()`, which applies the base-key
tie-break and the size check for fallback fingerprints, against the 90% threshold.

**Finalize**: `apply_finalize_result` runs in one transaction:
- deletes `item_file` rows of removed files;
- deletes `item` rows with no image file left;
- for items with image files left, updates the mark (`NONE` for a partial entry) and keeps the
  rating.

**Durability**: Each mark, rating, restore or finalize update is one transaction, committed before
the UI shows the new state as saved.

**Migration**: `user_version` is checked at startup. A database with a newer version is opened
read-only and a warning is shown; it is never overwritten.
