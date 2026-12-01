# role-model-mapping

Author: [torch817](https://github.com/torch817). Licensed under MIT.

A portable, evidence-first procedure for choosing a model and route for each agent role. It is a skill directory: `SKILL.md` is the entry point, `references/` holds the detail, `scripts/` holds deterministic stdlib helpers, and `tests/` proves the audited behaviours.

It contains **no measurements**. Every model, price, score and URL shipped here is fictional and marked as such.

## Why

A single leaderboard score cannot answer "which model for the planner, the patch executor, and the reviewer". Those are three different acceptance tests. This skill makes the unit of evidence a field record with a value, unit, source, dates, confidence, and a declared scope, then lets a deterministic planner decide what to reuse and what to collect — and only that.

The model is deliberately boring: a store is JSON, the planner is a script, the report is markdown. Any agent runtime that can read markdown and run Python 3.9+ can use it.

## Install

Copy this directory into the skills directory used by your agent runtime, keeping the directory name `role-model-mapping` (the loader indexes by directory name and frontmatter `name`). Nothing outside this directory is required, and the skill writes nothing on its own.

## Use

```bash
# 1. describe roles (markdown cards), then record evidence in a store outside this skill
python3 scripts/evidence_store.py validate <store>.json

# 2. decide what to reuse, refresh, hold — before collecting anything
#    pass the time you write the plan so plan-first can be checked later
python3 scripts/evidence_store.py plan <store>.json --as-of 2026-03-10 --role planner \
    --generated-at "2026-03-10T14:00:00Z"

# 3. after collecting only the refresh list, write a receipt and append the ledger
python3 scripts/evidence_store.py ledger <data-dir>/cache-ledger.jsonl \
    --plan plan.json --run-id run-2026-03-10 --receipt receipt.json

# 4. price the workload and state team success honestly
python3 scripts/economics.py cost --workload workload.json
python3 scripts/economics.py success --p 0.9 0.85 0.8 --model bounds
```

`plan` reports `planned_network_needed`. That is a property of the plan, not proof about what happened; only a collection receipt records observed calls. Pass `--generated-at` when you write the plan: the ledger compares that persisted time with the receipt's collection window, names fields collected outside the refresh list, and reports `plan_compliance` as `met`, `violated`, or `unknown`. A missing receipt or an unrecorded timestamp stays `unknown` — never proof that the run stayed quiet.

## Store format

`role-model-evidence-store/v2`. One canonical model may hold model-level fields (quality, capability, refusal, provider privacy) and several route records (price, latency, availability). A route identity is `route_id@revision` **plus** its settings object, so a reasoning-effort change invalidates a price even when the revision string does not move.

Fields declare their scope. Missing mandatory scope is a validation error, not a warning. `as_of`, `retrieved`, and `verified` are separate dates; freshness runs from the last successful check, so re-verifying an unchanged price is reuse, not a re-fetch.

v1 stores are not planned directly:

```bash
python3 scripts/evidence_store.py migrate old-v1.json --out new-v2.json --at 2026-03-10
```

The migration preserves values, rewrites route scope, marks absent benchmark identity components `unrecorded`, and quarantines records whose scope cannot be bound instead of guessing.

## Verify

```bash
python3 scripts/check_skill.py
python3 -m unittest discover -s tests -v
```

`check_skill.py` covers structure, frontmatter limits, stage order, links, portability, package completeness, the fictional example, every eval fixture, the ledger/receipt contract, and the economics arithmetic. The unittest suite pins the quality-audit regressions, including the exact cases that failed in the previous release, plus collection governance: outside-plan fields, plan-first chronology, unknown timestamps, and effort-split comparability groups.

`tests/compare_baseline.py --module <path>/scripts/evidence_store.py` runs the same four probes against an older pinned copy so a before/after claim can be reproduced rather than asserted.

## Fictional example

`examples/fictional-store.json` and `examples/fictional-report.md` show one complete decision: a chosen planner, a conditional executor, and a HOLD for a reviewer whose privacy evidence conflicts. Everything in them is invented.

## What this does not do

- It does not change routing, configuration, or deployments.
- It makes no network calls and runs no benchmarks.
- It cannot tell you whether a prose recommendation is persuasive; that needs a human or an independent verifier.
- It does not prove that an agent using the skill chooses better models than one without it. That behavioural comparison is a separate experiment; this repository only establishes that the procedure, planner, and arithmetic behave as specified.

## License

MIT — see `LICENSE`.
