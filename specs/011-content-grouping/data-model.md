# Data Model: Content-Aware Grouping (feature 011)

No catalog change: the content vectors are already stored by feature 010 (`item_description`,
schema v7). This feature only reads them.

## Inputs to `core.grouping.suggest`

| Name | Type | Rules |
|------|------|-------|
| `content` | `Mapping[str, Vec \| None] \| None` | Key: item base key. `Vec`: unit-length float32 vector (feature 010 `core/descriptions.Vec`). `None` value: described but unreadable. Map `None`: no content signal (version 4 behaviour). Only photos whose description matches the current `MODEL_ID` and file signature are included. |

## Thresholds (extends `core.grouping.Thresholds`)

| Field | Type | Default | Constraint |
|-------|------|---------|------------|
| `c_same` | float | 0.90 | 0 < `c_change` < `c_anchor` ≤ `c_same` ≤ 1 |
| `c_anchor` | float | 0.85 | see above |
| `c_change` | float | 0.50 | see above |
| `s_content_look` | float | 0.50 | 0 ≤ value ≤ `s_near` |
| `c_gap` | float (s) | 120.0 (= `hard_gap`) | ≥ `burst_gap` |
| `c_keep` | float | 1.01 (off) | > `c_change`; > 1 disables the veto |

Defaults are calibrated on private shoots C, D and E ([research C8](research.md)); results in
`checklists/validation.md`.

## Day availability (state)

A day is **content-ready** when every photo of it outside user groups is in `content` (a vector
or `None`). Only content-ready days use rule 4c; others behave as version 4. The window passes
`content` built from `DescriptionsController.index` plus `unreadable` (and missing files as
`None`, like descriptors).

## Grouping version

`GROUPING_VERSION` 4 → 5. The value is reported by the grouping report; suggested groups are not
stored per version (refined days are recomputed on every open).
