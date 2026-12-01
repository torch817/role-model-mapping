# Changelog

All notable changes to this skill. The store schema is versioned separately in the store's own `schema` field.

## [2.1.1] — 2026-12-01

Patch release. Store, plan and receipt schemas stay at v2/v2/v1; existing stores, plans and receipts remain readable.

### Fixed

- Freshness policy: an explicit `null` `max_age_days` is rejected with a typed error (exit 2) instead of reaching a comparison with `None`; an absent key still inherits the default.
- Economics: NaN and infinity prices, and costs that overflow, are refused with `EconomicsError` (exit 2), and JSON output forbids non-finite literals.
- Economics: a retry cap too large to represent as a finite number (`max_attempts: 10**400`) is refused with `EconomicsError` (exit 2) on every `expected_cost` path and in `effective_success`, instead of escaping as an untyped `OverflowError`.
- Economics: a malformed cost workload — non-object file, missing required keys, non-object `input_tokens` or `prices`, unreadable or non-JSON file — is refused with a typed error before any field is read; the workload file is closed after reading.
- Benchmark identity: a `quality_benchmark` value without a structured `benchmark` identity is a validation error (`validate`, `validate --strict` and `plan` exit 2), and identity-less quality entries remain visible in comparability as `unknown` and rank-ineligible instead of being silently skipped. Migration already quarantined the same shape.
- Benchmark identity: a mixed set — one entry with a recorded identity, one without — reports `unknown`, not `mismatch`; a definite identity difference is claimed only between two recorded identities, while a unit difference still reports `mismatch`.
- Ledger: the plan shape is validated before any recorded field is read, so a malformed plan fails with `StoreError` (exit 2) and writes nothing; an entry is serialized before the ledger is opened, so a bad entry cannot create or truncate it; existing lines that are not JSON objects and ledger IO errors are typed errors.
- Migration: a write failure for `--out` is a typed `StoreError` (exit 2) instead of a traceback.

### Tests

- Added regression coverage for every repair: 7 freshness-policy tests, 25 finite-economics tests plus a re-runnable 74-case probe, 10 workload-shape tests, 8 benchmark-identity tests, 8 ledger tests and 1 migration IO test. Full suite: 149 tests.

## [2.1.0] — 2026-12-01

Additive. Store, plan and receipt schemas stay at v2/v2/v1; existing plans and receipts remain readable.

### Fixed

- The documented `unplanned_collection` flag keeps its meaning — calls made when the plan expected none — but receipt fields outside the refresh list are no longer silent when `planned_network_needed` was true. The ledger now records `unplanned_fields_outside_plan` and a `receipt_fields_outside_plan` violation.
- Ledger entries state `collection_observed`, `plan_chronology`, `chronology_basis`, `violations`, `warnings`, and `plan_compliance`. A missing receipt, a date-only timestamp, or a collection start that was not recorded yields `unknown`, never compliance.
- Plan provenance is explicit: `plan` accepts `--generated-at` / `--generated-by` and persists them in the plan artifact. `build_plan()` accepts an optional `provenance` argument and never reads the wall clock, so default plans remain deterministic and byte-identical across runs.
- Receipts may record `started_at` and `ended_at`. A collection that ended before the plan, or started before it, is a violation; a receipt with only its end time cannot prove plan-first. Timestamps are treated as untrusted attestation, not tamper-proof telemetry.
- Comparability reports now include deterministic `groups` and `rank_eligible`. Public effort and cohort are documented as part of benchmark identity, deployed effort as a route setting, and a published rank is not a quality value.

### Documentation

- Three price levels — catalog, account accounting, invoice — are distinct fields with distinct scope and dates.
- Cache-hit share is route-bound; transferring it is an assumption with a break-even sensitivity.
- Failure and availability observations require route, window, read cutoff, numerator/denominator, strata, and outcome definition.
- Derived and calculated citations carry their own date or point to dated inputs; superlatives require a metric and a named eligible set.
- A conditional choice naming its check is a complete state; no extra gate may be invented, and the user's own hard constraints still filter first.
- `references/deployment-bindings.md` documents optional, generic deployment bindings and a pre-apply checklist that grants no permission and is unused by a pure recommendation.

### Tests

- Added `tests/test_collection_governance.py` (18 tests) and three fictional scenario fixtures: outside-plan collection, retroactive/unknown plan chronology, and public-effort mismatch. Full suite: 90 tests.

## [2.0.0] — 2026-12-01

Rework from the quality audit of 1.1.0. The store schema and plan schema are breaking; old stores are migrated explicitly, never reinterpreted.

### Breaking

- Store schema is `role-model-evidence-store/v2`; plan schema is `role-model-refresh-plan/v2`.
- A model record holds model-level fields plus a `routes` array. Price, latency, and availability records live on a route.
- Route identity is `route_id@revision` **plus** a `settings` object; a settings change invalidates route-scoped records even when the revision string is unchanged.
- `invalidated_by` is gone: `scope` is the single, authoritative declaration of what a value depends on.
- Benchmark identity now has seven components: `name`, `version`, `harness`, `split`, `settings`, `denominator`, `n`.
- `plan` emits `planned_network_needed`, not `network_needed`. There is no single field that claims collection happened.
- `ledger` takes an optional `--receipt`; without it, the entry records `collection_receipt: null`.
- v1 stores are refused by `validate` with a migration instruction.

### Fixed (audit findings)

- Re-verifying an unchanged value no longer triggers a re-fetch: `verified` is a first-class date and age runs from `max(retrieved, verified)`. Reuse is reported as `reverified`.
- A price without route or provider scope, or a privacy/refusal record without provider scope, is now a validation error. Migration quarantines such records instead of leaving them reusable.
- Two routes of one canonical model are representable: quality is collected once at model level, route-scoped fields are collected per route, and an unchosen route yields a `route_selection_required` hold instead of a guess.
- The total-cost formula is dimensionally explicit: per-million normalization, a disjoint prompt split, cache-write pricing, separate reasoning billing, and retries priced as extra attempts (`scripts/economics.py`).
- Team success is a conditional chain or a Fréchet range; the unconditional product was removed from the core, the recommendation reference, and the report template.
- A plan no longer claims to prove that no network call happened; `planned_network_needed` and `collection_receipt` are separate, and a contradictory receipt is refused.
- Core order is lookup/import → validate → plan → targeted fetch → append → re-plan.
- Freshness policy types are checked: `max_age_days` is a non-negative integer or `"unlimited"`; `"forever"` exits 2 with a message instead of raising `TypeError`.
- The planner row no longer lists cache-read price as irrelevant; the roles reference states that any role with a repeated prefix prices cache reads and writes.

### Added

- `scripts/economics.py` — deterministic cost, retry, conditional-success, and bounds arithmetic.
- `scripts/evidence_store.py migrate` — v1 → v2 conversion with quarantine and a migration log.
- `tests/` — 60+ stdlib tests pinning the audit regressions, plus `compare_baseline.py` for same-task before/after probes.
- `examples/fictional-store.json`, `examples/fictional-report.md` — clearly fictional end-to-end example.
- `README.md`, `LICENSE`, this changelog, and a test-only CI workflow.

### Removed (and why)

- `invalidated_by`: a per-record override could drop a scope key and let a value survive the change it depended on. `scope` now decides invalidation, and a declared key is always honoured.
- `network_needed` in the plan and ledger: one boolean cannot distinguish "the plan required no collection" from "the run made no calls".
- Model-level latency records: latency is a route fact, and a model-level record let a route change reuse a measurement from another tier.
- Four-component benchmark identity: it made different splits and prompt configurations look comparable.
- Direct planning of `role-model-evidence-store/v1`: it would reinterpret old records under new rules.

### Behaviour changes to know about

- Latency must be route-scoped. A route revision move now invalidates latency records that v1 would have reused.
- A model-level field may not declare route scope; endpoint-specific capability or privacy facts belong on the route record.
- A quality benchmark is always model-level. Configuration differences are captured by the benchmark `settings` component, which blocks comparability rather than creating a second quality record.
- Values recorded under a benchmark identity containing `unrecorded` are reused but never ranked: unknown is not a match.

## [1.1.0] — baseline before the audit

Three-stage procedure, conditional role card, field-level evidence store, freshness policy, targeted refresh, cache ledger, fictional fixtures. Archived as the pinned baseline for the 2.0.0 comparison; no further changes.
