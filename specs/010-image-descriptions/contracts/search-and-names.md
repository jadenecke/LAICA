# Contract: Search, Similar Photos and Content Names (feature 010)

Starting values; *calibrate* on `testdata/` only (research R6, R7).

## Find field (Mod+F)

- One field for persons, objects and free text. Persons and objects are suggested while typing as
  today; **Enter** on text that is not a chosen person or object runs a **text search**.
- The field's placeholder says "Person, object, or describe the photo (English)".
- With `descriptions.enabled` off, Enter on free text says "Describing photos is off (Settings)".

## Text search

1. `q` = the typed text, trimmed; ≤ 3 words → "a photo of {q}".
2. `t` = text vector of `q`; `n` = text vector of "a photo" (cached).
3. For every described photo `p`: `raw = t · p`, `score = raw − n · p` (+ `B_CAPTION` = 0.02 when
   every word of the original query of 3+ letters is in the caption, case-insensitive).
4. Match: `score ≥ T_MATCH` (0.03) and `raw ≥ T_RAW` (0.20). Order: score, then gallery order.
5. Result: the gallery shows only the matches, best first, group bands hidden; the filter line
   reads `“{text}” · {n} photos` (+ ` · {m} not described yet`). No match: "No photos match
   “{text}”", the gallery unchanged.
6. Combines with the other filters (marks, stars, people, objects, types, suggested): a photo must
   pass all.
7. Cleared by `filter.clear` (Escape in the gallery) or the filter chip; the selection stays.

## Similar photos (Alt+S)

- Query = the selected photo's vector; matches `v · p ≥ T_SIMILAR` (0.90, calibrated T039), the
  photo itself first, then by similarity, at most 100. Same view, chip `Similar to {name} · {n} photos`.
- A photo without a description: "This photo is not described yet".

## Description line (sidebar)

- One line under "Type": the caption with a "Suggested" style (dim, italic), words clickable.
- Clicking a word runs a text search for it; **Alt+D** searches for the whole caption.
- Not ready: "Describing…" (and the photo is queued first).

## Content names

- `name_from(caption)`:
  1. strip; drop a leading "a", "an", "the", "there is", "there are";
  2. cut before ", " and before " that " / " while " / " which " / " who ";
  3. drop "is", "are", "standing", "sitting", "looking", "posing", "smiling", "holding";
  4. keep at most 4 words that are not articles; drop trailing prepositions and articles;
  5. first letter upper-case. Empty result → no content name.
- Neighbouring groups (same day) with equal names get the start time appended: `Beach 18-40`.
- Only when all photos of the group are described, the preference is on and the user has not
  named the group.
