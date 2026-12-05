# Data Model: Cleanup and Polish (feature 008)

**No schema change.** The culling catalog stays at v5 and `people.sqlite3` is unchanged. No new
preferences.

## Changed behaviour of existing data

| Item | Change |
|------|--------|
| Preference `view.sidebar_layout` (JSON `{section title: height}`) | The titles "Filter" and "View" no longer exist in the sidebar; their stored heights are ignored and dropped on the next save. Nothing else changes |
| Finalize with an empty removal plan | Returns an empty result; `SessionStore.apply_finalize_result` is **not** called, so catalog and files stay untouched |
| `faces.EXAMPLES_STORE_ALL` | Unchanged value (`True`); marked temporary until the app's finalization |

## UI state (not stored)

- **StatusPanel**: two new items, *view* and *filters*. Each item has its text (computed) and
  its detail box (`StatusPopup`, kinds `"view"` and `"filters"`). See
  [contracts/status-bar.md](contracts/status-bar.md).
