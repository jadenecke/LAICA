# Contract: Grouping Rules, version 5 (rule 4c: content)

Extends [feature 003's rules](../../003-photo-groups/contracts/grouping-rules.md) (rules 1–8) and
[feature 007's rule 4b](../../007-object-recognition/contracts/subject-rules.md). Everything not
listed here is unchanged. `GROUPING_VERSION` becomes 5.

## Inputs (added)

- `content`: for each analysed photo its content vector (feature 010, unit length) or `None`
  (described but unreadable). Passed to `suggest(..., content=)`; absent (`None`) when
  descriptions are off or unavailable.

## Constants (calibrated 2026-12-16 on private shoots C, D and E, research C8)

| Name | Value | Meaning |
|------|-------|---------|
| `C_SAME` | 0.90 | Content similarity to the previous photo at or above which the look bar relaxes |
| `S_CONTENT_LOOK` | 0.50 | Look similarity to the previous photo then needed (instead of `S_NEAR` / `S_BURST`) |
| `C_ANCHOR` | 0.85 | Content similarity to the group's first photo needed for that relaxed join |
| `C_CHANGE` | 0.50 | Content similarity at or below which the content clearly changed |
| `C_GAP` | 120 s (= `HARD_GAP`) | Up to this gap a relaxed join is allowed (longer gaps did not help) |
| `C_KEEP` | 1.01 (off) | Content similarity at or above which a clear change of subject (4b) does not split |

All are fields of `Thresholds` so the report can sweep them.

## Rule 4c

Applies only on a refined day (rule 4) whose photos outside user groups are all in `content`.
For neighbours *a* → *b* with anchor *f* (stack covers stand for stacks, as in rule 4), when
`content[a]`, `content[b]` and `content[f]` are vectors, with `c = cos(a, b)`, `cf = cos(b, f)`,
`s = sim(a, b)` (look) and gap Δt:

1. **Same content** — *b* also joins when Δt ≤ `C_GAP`, `sim(b, f) ≥ S_ANCHOR`, `c ≥ C_SAME`,
   `cf ≥ C_ANCHOR` and `s ≥ S_CONTENT_LOOK` (even if rule 4 / 4b did not join).
2. **Clear change** — if *b* would join and `c ≤ C_CHANGE`, it joins only when Δt ≤ `BURST_GAP`
   and `s ≥ S_CHANGE_LOOK` (the same burst exception as rule 4b).
3. **Combination with 4b** — the join of rule 4 / 4b and 4c.1 is computed first; then a clear
   change by either 4b (unless `c ≥ C_KEEP`) or 4c.2 applies its burst exception. Order of evaluation does not change
   the result (deterministic, rule 8).
4. If any of the three vectors is missing (`None` or not described), rule 4c does not apply to
   that pair; rules 4 / 4b decide.
5. A gap above `max(HARD_GAP, C_GAP)` or another day always splits; stacks are never split (004).

## Guarantees

- `content=None` gives exactly the version 4 result (SC-004); tests compare both on synthetic
  fixtures.
- User groups, decisions and files are never changed (rules 5, 7).
- Deterministic (rule 8).

## Test obligations

- Synthetic vectors (`tests/helpers`): same scene with different look within 60 s → joined;
  different content with similar look 5 s apart → split; the same pair 1 s apart with look ≥
  `S_CHANGE_LOOK` → joined; slow content drift → the anchor stops chaining; a missing vector →
  version 4 for that pair; a day partly described → version 4 for the day; `content=None` equals
  version 4 on every fixture of `tests/unit/test_grouping.py`.
- Reference evaluation (manual, user's labelled shoots): `grouping_report --content` before
  and after; results recorded in `checklists/validation.md` (SC-001, SC-002).
