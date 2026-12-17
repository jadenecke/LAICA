# Research: Subfolders (feature 012)

## S1. How a photo in a subfolder is identified

**Decision**: `Item.base_key` = relative POSIX path of the base name, case-folded as today
(`b/c/img_1`); `ImageFile.name` = relative POSIX path with the original case (`B/C/IMG_1.JPG`).
The folder's own photos keep `img_1` / `IMG_1.JPG`.

**Rationale**: About 40 places read files as `folder / f.name` (metadata, previews, decode pool,
cache keys, finalize, export, viewer); a relative name keeps all of them correct without change.
Existing catalogs stay valid: their keys are exactly the top-level keys (FR-015). `pathlib` accepts
`/` on Windows. Case-folding the whole key keeps today's rule that `IMG_1.JPG` and `img_1.cr3`
pair, now per directory.

**Alternatives considered**: a separate `subfolder` column in every table (schema v8 migration,
every query and every key lookup changes); one catalog per subfolder (groups, people and Finish
would have to span several sessions; the user wants one pass); absolute paths as keys (break the
moved-folder restore and existing catalogs).

## S2. What is scanned

**Decision**: depth-first `os.scandir`, all depths. Skipped: directories whose name starts with
"."; symbolic links to directories (`is_dir(follow_symlinks=False)`); a fixed list of system
folders, case-insensitive: `$RECYCLE.BIN`, `System Volume Information`, `.Trashes`,
`.Spotlight-V100`, `.fseventsd`, `@eaDir` (Synology), `#recycle`, `#snapshot`, `.@__thumb`
(QNAP), `lost+found`. Files in a directory pair only within that directory. An unreadable
directory is skipped and reported. Files: unchanged rules (`formats.role_for`).

**Rationale**: Hidden and system folders never hold the user's shoot but can hold thousands of
cached thumbnails (NAS); not following symlinks prevents loops and duplicates.

**Alternatives considered**: a depth limit (the user asked for all subfolders; camera cards are 2–3
levels deep); following symlinks with loop detection (duplicates when a link points inside the
tree).

## S3. Order and the folder as the outermost separation

**Decision**: Folder key = tuple of path parts with natural ordering (digits compared as numbers,
case-insensitive), the opened folder's own photos (`""`) first, then depth first
(`A`, `A/x`, `B`). Within a folder the existing order (capture time or file name). The gallery
starts each folder with a heading line across the full width; a folder change always starts a new
line (also with bands off), and a day mark inside it stays as it is. No heading when only the
opened folder itself has photos.

**Rationale**: The user asked for the folder structure to be more distinct than the day
separation: a full-width heading with the path is stronger than the day mark (an accent bar plus a
date on the first photo). Natural order matches file managers (`Card2` < `Card10`).

**Alternatives considered**: a collapsible tree panel (new UI, against principle IX, and the
gallery already scrolls); folders sorted by their first capture time (interleaves cards shot in
parallel; the user's naming is the intended order).

## S4. Grouping and stacks never cross a folder

**Decision**: `suggest` partitions photos by `(subfolder, day)` instead of `day`; everything inside
a partition is unchanged. `Grouping` numbers "Series n" per (subfolder, day). Stack recognition
runs once per subfolder. User edits whose result would mix folders (drop onto another folder's
group or boundary, move to group, merge, add to stack) raise a boundary error; the window shows
"Groups stay within their folder" and changes nothing. `GROUPING_VERSION` 6 (flat folders: same
result as 5, test SC-003).

**Rationale**: A partition boundary is the strongest separation the algorithm has (stronger than
the 120 s hard gap and the day). Refusing cross-folder joins keeps the gallery's folder sections
consistent: every group sits under exactly one heading.

**Alternatives considered**: a very large time penalty at folder changes (still joinable by look
or content, not "more distinct"); allowing manual cross-folder groups (a group would need two
headings or would hide in one folder).

## S5. Keeping decisions when subfolders are off

**Decision**: `SessionStore.open(folder, scanned, scope=Scope.TREE | Scope.TOP)`. With `TOP`, stored
items whose key contains `/` are out of scope: not loaded, not marked missing, not pruned, their
rows (marks, groups, faces …) untouched. Groups that contain out-of-scope members are loaded with
the in-scope members only (none can mix, S4). The preference `folders.subfolders` (default `true`)
selects the scope; changing it reopens the folder.

**Rationale**: Today every stored item not in the scan is flagged missing and pruned at the next
open: turning subfolders off would delete their decisions (SC-004).

**Alternatives considered**: a filter on the gallery only (still scans and analyses the whole tree,
so "off" would not be the old behaviour); a per-folder exclusion list (more UI; can follow later).

## S6. Very large trees

**Decision**: `scan_folder(..., limit=20_000)` stops counting at the limit and reports it; the
window asks "Open all N+ photos in this folder and its subfolders, or only the N photos directly
in it?" before the session opens. The answer applies to this opening only.

**Rationale**: Opening a whole library by mistake would start hours of analysis and a huge catalog
(principle IV). 20,000 is well above any shoot and above the perf fixtures.

**Alternatives considered**: no guard (risky); a hard maximum (blocks legitimate large events).

## S7. Watching a tree

**Decision**: `FolderWatcher` takes the list of scanned directories and polls each with `os.stat`
once per second (names compared while fresh, as today). A changed directory triggers the existing
rescan (whole tree, worker thread), which also finds new subfolders (their parent's mtime changed).

**Rationale**: Keeps the polling design (research R10 of feature 001: native watchers stall the GUI
thread on large directories); tens of `stat` calls per second are negligible.

**Alternatives considered**: `QFileSystemWatcher` on every directory (the known stall, multiplied);
watching only the root (misses changes inside subfolders).

## S8. Export and removal; folder names in group names

**Decision** (user decision 2026-12-17): the export does **not** recreate the folder structure; it
is planned exactly as for one folder (group folders and one `Singles` directly in the target, stack
sub-folders, the existing clash suffix " (2)"). Instead the folder contributes to the group name:
when the opened folder has subfolders with photos, the suggested name and the content name of a
group in a subfolder start with the folder label and " · " ("Card10 · 2026-05-17 14-30 Series 1",
"Card10 · cake on a table"). The label is the subfolder's last path part; when two subfolders share
it, their whole relative paths joined with " › ". The folder's own groups and names given by the
user are unchanged. Content names stay unique per folder (feature 010 rule), and the prefix makes
them unique across folders. With the number prefix (feature 009) one running number goes through
the whole export in gallery order (folder, then capture time). The target may not be the shoot
folder or inside it (unchanged). Removal: `finalize` already joins relative names; the overview
labels files with their folder.

**Rationale**: The user wants the export to look like today's; the folder remains visible where it
matters (group names, gallery headings) and keeps groups of different folders apart in the export.

**Alternatives considered**: mirroring the tree below the export folder (rejected by the user);
prefixing the user's own names (would change what the user typed); a separate `Singles` per folder
(the export should look like one folder).

## S9. Moved-folder restore, people and descriptions

**Decision**: Unchanged code paths with relative keys. The moved-folder restore matches photos by
fingerprint and uses names only as tie-breakers; relative names are fine. People, descriptions,
quality and subjects are keyed by `base_key` and span the tree. A text search shows matches without
folder headings (like without group bands).

**Rationale**: No per-folder special cases are needed beyond the boundaries in S4.

**Alternatives considered**: searches per folder (the user searches the shoot).
