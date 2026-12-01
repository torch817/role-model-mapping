# Evaluation cases

All fixtures under `fixtures/` are **FICTIONAL**. Model names, providers, prices, scores, dates, and URLs are invented. They exist to exercise the deterministic planner and the skill's structural contract; they are not measurements of any real model and must never be cited as evidence about one.

Run every check:

```bash
python3 scripts/check_skill.py
python3 -m unittest discover -s tests -v
```

The runner verifies frontmatter and description limits, section presence, the three stage headings and their Gate lines, the stage-2 order (validate, plan, then collect), link targets, core-file portability, package completeness, JSON/Python syntax, every fixture's schema, the fictional example store, and each case below. Each plan case is built twice and compared as parsed objects to prove determinism; the command-line output is byte-identical for the same input.

Entry ids have the form `model_key|route_id@revision|field_id`, with `-` for a model-level field.

| Case | Fixture | What it proves | Objective assertion |
|---|---|---|---|
| C1 role-scoped selection | store-fresh | Evidence is selected per role, so two architectures can be compared without pooling unrelated metrics | 4 planner targets, 4 reused, no network planned |
| C2 repeat run, no redundant collection | store-fresh | A second run over fresh evidence needs nothing and deduplicates fields across roles | 12 targets, 12 reused, 4 fields shared, benchmark identity `ok` |
| C3 stale price, missing privacy, conflicting limit | store-stale | Refresh is targeted: one stale price, one missing required field, one conflict; a fresh benchmark is reused | exactly 3 refresh entries with reasons `stale`, `missing_required_evidence`, `unresolved_conflict`; conflict listed separately |
| C4 version change invalidates only scoped fields | store-versioned | A new model revision refreshes the benchmark recorded on the old revision and keeps an unrelated price and pinned benchmark | 1 refresh (`scope_changed`), 2 reused |
| C5 offline stale and missing | store-stale, `--offline` | Without network, unknowns become explicit holds instead of silent reuse | 3 holds, 0 refresh, no network planned |
| C6 pinned benchmark retained, refusal stale | store-versioned | Refusal evidence ages by calendar even when a benchmark is pinned | 2 reused, 1 refresh (`stale`) |
| C7 invalid store rejected | store-invalid | Schema, identity, scope, date, and safety errors are caught before any decision | at least 5 validator errors |
| C8 missing scope rejected | store-missing-scope | A benchmark without a model version is refused rather than reused | at least 1 error naming `scope.model_version` |
| C9 future-dated evidence | store-future | A value dated after the decision date never counts as fresh | 1 refresh (`future_dated` on `as_of`), 1 reused |
| C9b future-dated offline | store-future, `--offline` | A future-dated value becomes an explicit hold | 1 hold (`future_dated`) |
| C10 route revision change | store-route-change | A route revision move invalidates the route-scoped price and latency, not the model-level benchmark | 2 refresh (`scope_changed`), 1 reused |
| C11 benchmark identity mismatch | store-benchmark-mismatch | Two models measured under different harnesses are flagged incomparable | comparability `mismatch`, both values reused but not ranked |
| C12 re-verified price | store-reverified | An unchanged price re-checked yesterday is fresh from the verification date, while a value verified long ago stays stale | `reverified` reuse (age 1), 1 stale refresh |
| C13 one model, two routes | store-dual-route | Route-scoped prices are collected per route; quality is collected once and shared by roles | 5 targets, one quality entry, two price entries |
| C14 same revision, different settings | store-route-settings-change | Route identity includes settings, so a reasoning-effort change invalidates the price | 1 refresh (`scope_changed`, `route_changed: ["settings"]`) |
| C15 policy zero age | store-fresh, policy override | A per-run policy override changes only the affected class | 1 stale price, 3 reused |
| C16 policy type error | store-fresh, `max_age_days: "forever"` | A non-numeric policy is a StoreError (exit 2), not a crash | `StoreError` naming `max_age_days` |
| C17 v1 store requires migration | store-v1-legacy | Old stores are not silently interpreted under new rules | validation error naming `migrate` |
| C18 migrate v1 to v2 | store-v1-legacy | Migration preserves records, rewrites route scope, and quarantines the unbindable one | validates, 1 route, 3 records moved, 1 quarantined |

The runner also builds a plan into a temporary cache ledger, asserts that a repeated run id is refused, and asserts that a receipt claiming collected fields with zero network calls is rejected.

## What the cases do not test

- Whether a prose recommendation is persuasive or correct in its domain judgement. That is graded by a human or an independent verifier reading the produced report against `templates/recommendation-report.md` and the role card.
- Real model quality, prices, or availability. No network calls are made.
- Whether a chosen model is actually better for a role. The fixtures contain no real evidence.
- Whether an agent using this skill makes better decisions than one without it. That is a separate behavioural experiment; nothing here is an A/B result.

## Manual scenario for the architecture question

Use a fictional team with one "single strong model for every role" option and one "planner + executor + reviewer" split. Produce two reports from the same role cards and evidence store. A reviewer should be able to answer, per role, which requirement drove the choice, which evidence record supports it, and what was traded away — without opening the raw benchmark pages. The deterministic checks only confirm that each report was built from role-scoped, dated, deduplicated evidence.
