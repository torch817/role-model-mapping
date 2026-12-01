# Model–role recommendation: `<team / project>`

Date: `<YYYY-MM-DD>` · Status: **PROPOSED | CONDITIONAL | HOLD** · Store: `<data-dir>` · Roles analyzed: `<n>`

> Scope: analysis and recommendation only. No routing, configuration, provider, or deployment change was made or is authorized by this document.

## 1. Scope and decision

- Decision: `<which roles, which environment, what the reader must choose>`
- Out of scope: `<roles not analyzed, cost of migration, procurement>`
- Decision date and data cut-off: `<date>` (all `as_of`, `retrieved`, and `verified` dates are relative to this)

## 2. Assumptions

| Assumption | Value / range | Source | Sensitivity |
|---|---|---|---|
| Calls per task per role | `<n>` | `<trace / estimate>` | `<high/med/low>` |
| Tokens per step | `<range>` | `<trace id or bound>` | `<...>` |
| Cached prefix share | `<0–100%>` | `<...>` | `<...>` |
| Public benchmark effort / cohort | `<public_effort=..., cohort and date>` | `<benchmark page>` | `<...>` |
| Retry / escalation rate | `<...>` | `<...>` | `<...>` |

## 3. Constraints applied

| Constraint | Applies to | Candidates eliminated | Consequence |
|---|---|---|---|
| `<privacy / region / modality / context / tools / quota / license / refusal>` | `<roles>` | `<models>` | `<eliminated / forced self-hosted / no effect>` |

## 4. Summary

| Role | Model@version | Route@revision (settings) | Decisive requirement | Evidence (id, as_of) | Confidence | State |
|---|---|---|---|---|---|---|
| `<role>` | `<model@version>` | `<route_id@revision>` (`<key=value>`) | `<...>` | `<field ids + dates>` | `<low/med/high>` | chosen / conditional / HOLD |

## 5. Rationale per role

### `<role-id>`

- **Requirement:** `<quoted from the role card, including acceptance and error cost>`
- **Applicable evidence:** `<metric name>` benchmark `<name@version, harness, split, settings incl public_effort, denominator, n>` record `<id>`, value `<v> <unit>`, as_of `<date>`, verified `<date or n/a>`, conditions `<...>`, confidence `<...>`; deployed route effort `<...>` (separate from the public effort); latency record `<id>` on `<route_id@revision>`; price fields `<ids>` and their level (catalog / account / invoice).
- **Choice:** `<model@version>` on `<route_id@revision>` — `<one sentence tying requirement to the metric>`.
- **Alternatives rejected:** `<candidate>` — `<specific reason: constraint, metric, cost, latency, incomparable evidence, or missing evidence>`.
- **Compromises:** `<harness or split mismatch, missing refusal data, small n, route not benchmarked>`.
- **Unknowns and confidence:** `<what would change the answer>`; confidence `<level>`.
- **State:** chosen / conditional on `<named check>` / HOLD.

## 6. Team cost and latency

| Role | Cost per role-task (currency) | Calls per task | Weighted cost | Latency on critical path |
|---|---|---|---|---|
| `<role>` | `<range>` | `<n>` | `<range>` | `<range>` |

- Cost basis: `<uncached / cache-read / cache-write tokens, output tokens, price ids and dates, retry probability and attempt cap>`.
- Team cost per task: `<range>` under `<cache and retry assumptions>`.
- Critical path: `<sum of sequential roles; max of parallel branches>`.
- End-to-end acceptance: `<P(R1) × P(R2|R1) × P(R3|R1,R2) = value>` **or** `<Fréchet range lower–upper>` with the model named. Never an unconditional product.
- Repair effect: `<1 − (1 − p)^k per role, if retries are allowed>`.
- Derived and calculated figures: `<each econ:/derived: citation with its own date or the dated input ids it uses>`.
- Cache-share sensitivity: `<measured on this route; any transfer to another route named as an assumption with its break-even share>`.
- Any superlative used: `<metric, unit, named eligible set, evidence dates>`.
- Two assumptions that would most change the ranking: `<...>`, `<...>`.

## 7. Evidence status

| Field class | Reused | Re-verified | Refreshed | Stale / held | Conflicts | Quarantined |
|---|---|---|---|---|---|---|
| `<class>` | `<n>` | `<ids>` | `<ids>` | `<ids + reason>` | `<field, competing values and sources>` | `<n>` |

- Store location and schema version: `<path>`, `<schema>`
- Plan: `<run id>`, `planned_network_needed: <yes/no>`, persisted plan time `<generated_at>`
- Collection receipt: `<receipt id, network_calls, started_at/observed_at>` or **collection not observed** (the plan alone does not prove that nothing was fetched)
- Plan chronology and compliance: `<plan_first / collection_before_plan / collection_straddles_plan / unknown / not_observed>`, `<met / violated / unknown>`, with violations `<codes>`

## 8. HOLDs and next actions

| Role | Missing / stale / conflicting field or unchosen route | Why it blocks | How to unblock | Owner |
|---|---|---|---|---|
| `<role>` | `<field>` | `<error cost, constraint>` | `<source or measurement>` | `<...>` |

## 9. What this document does not authorize

`<applying routes, paid tests, live probes, data disclosure, publication — each needs separate approval>`

Optional deployment bindings (only if applying was separately approved): `<role -> logical identifier (if any) -> provider route/model id -> consumers -> capability metadata>`; saved state: `<...>`; live state: `<observed traffic, or unobserved>`. Otherwise: `not requested; no binding, metadata, or deployment changed.`
