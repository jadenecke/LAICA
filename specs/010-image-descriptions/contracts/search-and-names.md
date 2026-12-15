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
   every word of the original query of 3+ letters starts a word of the caption or the detailed
   description, at most 2 letters longer, case-insensitive: "dog" → "dogs", not "car" → "carpet").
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

- Under "Type": the detailed description (two or three sentences, `<DETAILED_CAPTION>`, without a
  leading "The image shows"), or the caption when there is none, in a "Suggested" style (dim,
  italic), words clickable.
- Clicking a word runs a text search for it; **Alt+D** searches for the (short) caption.
- Not ready: "Describing…" (and the photo is queued first).

## Content names

- `name_from(caption)`:
  1. strip; drop a leading "a", "an", "the", "there is", "there are";
  2. cut before ", " and before " that " / " while " / " which " / " who ";
  3. drop "is", "are", "standing", "sitting", "looking", "posing", "smiling", "holding";
  4. keep at most 4 words that are not articles; drop trailing prepositions and articles;
  5. first letter upper-case. Empty result → no content name.
- Names are unique in the folder. Groups with the same name (any day, neighbours or not) get a
  word that tells them apart: a word of their captions and detailed descriptions (3+ letters, not
  a function word, not in the name) that is in at least half of the group's photos and in under
  half of every other same-named group's photos; the most common one, ties in the order of the
  representative photo's description: `Rug on a wooden floor · checkered`. A group without such a
  word gets its start time: `Rug on a wooden floor · 18-40`. A name that still repeats gets a
  number: `Beach · 09-00 (2)`.
- Only when all photos of the group are described, the preference is on and the user has not
  named the group.
