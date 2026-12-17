# Contract: Scan Rules (feature 012)

`core/scanner.scan_folder(folder, *, subfolders=True, limit=None)`; directory entries and `stat`
only, no image I/O (unchanged principle).

## What is scanned

1. The opened folder, and — when `subfolders` — every directory below it, depth first, in the
   folder order of [folder-order](folder-order.md).
2. A directory is **skipped** (with everything below it) when:
   - its name starts with `.`;
   - it is a symbolic link (or a Windows junction) to a directory;
   - its name, case-insensitive, is one of: `$RECYCLE.BIN`, `System Volume Information`,
     `.Trashes`, `.Spotlight-V100`, `.fseventsd`, `@eaDir`, `#recycle`, `#snapshot`,
     `.@__thumb`, `lost+found`.
3. A directory that cannot be listed is recorded in `unreadable` and skipped; the scan goes on.
4. Files: as before (`formats.role_for`; JPEG, RAW, sidecars); pairing and sidecar tying happen
   **within one directory only**.

## Keys and names

- `ImageFile.name` = path relative to the opened folder, POSIX separators, original case.
- `Item.base_key` = relative directory (case-folded) + `/` + case-folded base name; without a
  directory part for the opened folder's own photos (identical to before).
- Keys never contain `..`, a leading `/` or a backslash.

## Limit

With `limit`, the scan stops collecting subfolder photos once the total passes `limit`, sets
`over_limit` and returns the opened folder's own photos only. The window then asks (FR-014):
**Open all** (scan again without limit) or **Only this folder** (top level, this opening only).

## Scope and reconciliation

| Scope | Listed | Stored subfolder items not listed |
|---|---|---|
| `TREE` | whole tree | missing (as today), pruned at the next open if still missing |
| `TOP` | own photos only | untouched: not loaded, not missing, not pruned |

The preference `folders.subfolders` (default `true`) selects `TREE` / `TOP`; changing it reopens
the folder.

## Watching

The watcher polls every scanned directory (`directories` of the scan) once per second; any change
triggers the existing debounced rescan of the whole scope.
