---
name: role-model-mapping
description: Use when picking models per agent role with evidence.
version: 2.1.0
author: "torch817 (https://github.com/torch817)"
license: MIT
platforms: [linux, macos, windows]
metadata:
  hermes:
    tags: [model-selection, roles, evidence, cost, reuse]
    category: autonomous-ai-agents
---

# Role-Model Mapping

Assign a model and route to each real work role from reusable, field-level evidence rather than a global leaderboard.

This is analysis and recommendation only. Applying routes, changing configuration, running paid tests or live probes, disclosing private data, and deploying anything require separate authorization.

If a recommendation is later applied, `references/deployment-bindings.md` describes optional role-to-route-to-consumer bindings and a pre-apply checklist. That file grants no permission, mandates no aliases or deployment targets, and is unused by a pure recommendation.

## When to Use

- Planning or reviewing a multi-role agent system before models are fixed.
- Someone asks which model each agent should use, and why.
- A price, model version, provider, route, or filter setting changed and the current assignment must be re-checked.
- One strong model is being split into planner, executor, and reviewer roles, or the reverse.
- A proposal rests on a single universal score or on a benchmark table with no dates.

Not for: editing routing configuration, benchmarking models yourself, choosing a model for one trivial call, or evaluating an agent's behaviour on an already fixed model.

## Non-negotiables

1. Roles are described from work, not from model names, personas, or job titles.
2. Every model claim cites a field-level record: value, unit, metric definition, source, dates, confidence.
3. Hard constraints filter candidates before any quality comparison.
4. Insufficient evidence produces a conditional choice or HOLD, never a confident optimum.
5. Fresh cached evidence is reused; only missing, stale, changed, or incompatible fields are refreshed.
6. Never fabricate, extrapolate, or "typicalise" a metric. A gap is a gap.
7. Unknown scope is not compatibility: a price without its route, or a policy without its provider, is rejected or refreshed, never reused.
8. A re-verified unchanged value is fresh from its verification date; a plan proves only what it would fetch, never what was fetched.
9. Plan-first is proven only by a plan whose own generation time was persisted before collection began; a receipt that records only its end time cannot prove order.
10. Fields outside the refresh list are a violation even when the plan needed network. A missing receipt, an unknown timestamp, or an unobserved collection is `unknown`, never compliance.

## Stage 1 — Describe the real roles

Model the work each role does, then what that work demands from a model.

For each role write `roles/<role-id>.md` from `templates/role-card.md`. The card is conditional: capture what changes a model decision, mark the rest `n/a` with a reason.

Cover these thirteen points, as questions rather than a form:

1. prompts and tasks — shape, format, volume, variety;
2. decisions and operations — judgement versus mechanical action;
3. purpose, inputs, outputs, and the observable success test;
4. capabilities required — tools, structured output, vision, context, determinism, region;
5. model versus environment — what retrieval, validators, retries, and guardrails already supply;
6. context workload — input/output tokens per step, steps per task, repeated prefix share, peak context;
7. handoff contracts — schema, completeness, failure signalling, repair owner;
8. error consequences — reversibility, detection speed, blast radius, acceptance check, repair path;
9. critical path and interactions — latency inherited from position, fan-out, correlated failure;
10. optional modes, degradation, and the epistemic contract — may the role abstain or must it always answer;
11. privacy — data class, residency, retention, provider logging, exposure to secrets;
12. censorship and filtering — model, provider, and application layers, recorded separately;
13. false refusals on legitimate tasks — measured per layer, with the caveat that "uncensored" is not a quality claim.

Name roles after the work: `triage`, `planner`, `patch-author`, `reviewer`. If the success test or acceptance path is unknown, record it as an open question and do not recommend a model for that role yet.

Gate: each accepted role has a purpose, a success test, an acceptance/repair path, an explicit model-versus-environment split, and its hard constraints listed separately from preferences.

Detail: `references/roles.md`.

## Stage 2 — Select metrics and build evidence-backed profiles

Choose the few metrics that discriminate this role's work, then collect only those.

1. Locate the durable evidence directory chosen by the user or project, outside this skill.
2. Search it and the project's existing artifacts first; import historical findings with their provenance.
3. Validate before any collection decision:

   ```bash
   python3 scripts/evidence_store.py validate <store>.json
   ```

4. Plan the refresh for the decision date, persist when the plan was written, and let the plan choose the work:

   ```bash
   python3 scripts/evidence_store.py plan <store>.json --as-of YYYY-MM-DD \
       --generated-at "<ISO timestamp>" [--offline]
   ```

   `--generated-at` is explicit: planning never reads the clock on its own, so the same input still produces the same plan. Without it, chronology is `unknown`.

5. Fetch only the entries in the plan's `refresh` list; carry `hold` and `conflicts` into the recommendation. A plan with no refresh entries needs no network.
6. Append each new value as its own field record with scope and dates, then re-plan and confirm the refreshed fields are now reused.
7. Write a receipt with the collection window (`started_at`, `observed_at`, and optionally `ended_at`) and append the ledger entry. The ledger names each field collected outside `refresh` as a violation (`unplanned_fields_outside_plan`), and reports `plan_compliance: met` only when collection started after the persisted plan time and touched only refresh entries. Missing receipts and unknown timestamps stay `unknown`.

Records whose scope cannot be bound are refused at validation or quarantined by migration; they are never guessed into a route, provider, or revision.

Use several independent source families — preference arenas, composite indices, task-specific benchmarks, provider documentation — and keep them separate. Prefer primary sources and exact model revisions; a score for a model family is not a score for the deployed snapshot.

Latency, throughput, and cost each have several definitions, and the differences change decisions. Record which one: TTFT, output speed, end-to-end latency, time per task, published cost per task, tokens per task, or per-token price with cache and reasoning-token treatment. Published cost per task and your own calculated economics are different fields; never present one as the other.

Gate: every candidate has the evidence its role requires, each with provenance, or the gap is recorded as unknown. Missing evidence is never scored as poor quality.

Detail: `references/metrics-and-evidence.md`.

## Stage 3 — Recommend a model and route per role

1. Apply hard constraints first and record which candidates each one eliminated.
2. Compare survivors only on the role's applicable metrics, from compatible evidence.
3. Choose a route or configuration only where the role's requirements justify it. A single route and a single model are a complete answer; a cascade or fallback is an option to evaluate, never a required pattern.
4. Compute per-role and whole-team cost and latency from workload estimates, with stated assumptions and ranges. Use `scripts/economics.py` so the token split, the per-million normalization, and the retry spend are explicit.
5. Write the chain for every role:

   `requirement -> applicable metric and record -> choice -> rejected alternatives -> compromises, unknowns, confidence`

6. Mark the role HOLD or conditional when required evidence is missing, stale and unrefreshable, or conflicting.
7. A conditional choice that names its check is a complete result. Do not invent gates — a mandatory independent evaluation, a fixed case count, an external judge — that neither this skill nor the user's stated hard constraints require. The user's hard constraints still filter first.

One credible candidate per role is enough; alternatives exist to justify or challenge the choice, not to fill a table. The reader must see why *that* model for *that* role without re-deriving the analysis. End-to-end acceptance is a conditional chain, `P(R1) · P(R2|R1) · P(R3|R1,R2)`. When only per-role accuracies are known, report the Fréchet range and name the assumption; an independence product is one hypothesis, not the answer, and positively correlated roles fail together.

Gate: every role ends as chosen, conditional on a named check, or HOLD; team totals show their assumptions; no sentence claims a universal best model; any superlative names the metric and the eligible candidate set it ranks.

Detail: `references/recommendation.md`; output shape in `templates/recommendation-report.md`.

## Evidence reuse rules

- The store is a durable, user-chosen project directory; the skill directory stays immutable and holds no measurements.
- Keep three identities apart: canonical model (`provider/model@version`), full route (`route_id@revision` plus its settings object), and structured benchmark (`name`, `version`, `harness`, `split`, `settings`, `denominator`, `n`).
- A model may sit behind several routes: quality is recorded once at model level, while price, latency, and availability live on the route records. Rating two routes never duplicates the quality collection.
- Every field declares the scope its value belongs to; a field without its mandatory scope is rejected, and a changed scope key schedules a refresh of that field only.
- `as_of` is when the value became true, `retrieved` when it was first observed, `verified` when it was last re-checked unchanged. Freshness runs from the later of `retrieved` and `verified`; re-verification never rewrites the value date.
- Deduplicate by model, route, and field: a field needed by three roles is collected once and cited three times.
- Append and version. Preserve conflicting values side by side and surface the conflict instead of overwriting it.
- A benchmark comparison needs matching identity *and* matching unit; `unrecorded` components are unknown, never a match.
- The evidence cache is not a provider prompt cache; a cached-token discount is a cost input, not a measurement.
- Never store credentials, private prompts, customer data, or transcripts. Store extracted facts.
- Append a cache-decision ledger entry per run. Record `planned_network_needed` and, separately, a collection receipt; the planner does not observe network calls, so only the receipt describes what happened.
- The ledger reports violations and warnings. A receipt field outside `refresh` is a violation even when the plan needed network; `plan_compliance` is `met` only when a receipt shows collection started after the persisted plan time and collected nothing outside the refresh list. Missing receipts, date-only timestamps, and an unrecorded start are `unknown`, never proof of quiet.

Detail: `references/evidence-reuse.md`.

## Gotchas

- A leaderboard rank is not a role fit: preference votes rarely measure tool reliability, schema adherence, or long-context retention.
- A price without route, cache, batch, reasoning-token, and minimum-commit conditions is not comparable to another price.
- A benchmark ages by revision, not by calendar; a price ages by calendar, not by revision. One freshness rule cannot cover both.
- "Newest" and "best" are different claims, and neither replaces the role's acceptance test.
- Provider-side filtering can look like model refusal, and application guardrails can look like provider filtering; locate the layer before rejecting a candidate.
- Summing per-token prices across a multi-step agent underestimates cost: context grows and the cached prefix share decides the bill.
- Reasoning tokens billed inside output tokens must not be added again; a separate reasoning price is a separate line.
- A previous report is evidence, not truth; check its dates, model versions, and route revisions before reusing its conclusion.
- A benchmark identified only by prose cannot prove comparability: record its structured identity before comparing two models.
- Refreshing the whole model because one field went stale silently doubles collection cost and hides which field actually changed.
- A ledger entry with no receipt says what the plan needed, not that the network stayed quiet.
- A receipt field outside the refresh list is unplanned collection even when the plan did need network; the single legacy `unplanned_collection` flag does not catch it.
- A receipt that records only its end time cannot prove the plan came first. Persist the plan's own generation time and record when collection started.
- Two routes of one model are one model with two cost and latency profiles, not two candidates with two quality scores.
- A rank belongs to a cohort at a date and effort; it is not a quality value. Keep the public effort/cohort in benchmark settings and the deployed effort in route settings — they are different facts.
- A cache-hit share measured on one route does not transfer; using it elsewhere is an assumption with a break-even sensitivity, not a measurement.
- "Fastest", "cheapest", or "best" needs a named eligible set and metric; otherwise report the tradeoff.
- A derived or calculated figure carries its own date, or points to the dated input records it came from.

## Verification

```bash
python3 scripts/check_skill.py
python3 -m unittest discover -s tests -v
```

`check_skill.py` checks frontmatter and description limits, the three stage headings and their gates, the stage-2 order (validate and plan before collection), link targets, core-file portability, JSON and Python syntax, every fixture's schema, the fictional example store, and every case in `evals/cases.json` (each plan is built twice and compared as parsed objects to prove determinism). The unittest suite pins the audit regressions: re-verified freshness, mandatory scope, several routes per model, full route identity, benchmark split/settings/denominator, policy typing, migration, receipt separation, the cost/success arithmetic, and collection governance (outside-plan fields, plan-first chronology, unknown timestamps, and effort-split comparability groups). Then confirm the three stage gates above, that every role has a state, and that the report names its evidence dates, reused fields, and HOLDs.

## Files

- `references/roles.md` — the thirteen role-analysis points, model-versus-environment, refusal and privacy.
- `references/metrics-and-evidence.md` — metric definitions, pricing fields, provenance, source families, confidence.
- `references/evidence-reuse.md` — store layout, identity separation, scope rules, freshness policy, migration, receipt.
- `references/recommendation.md` — constraints-first selection, rationale chain, team totals, HOLD language.
- `references/deployment-bindings.md` — optional deployment bindings and a pre-apply checklist; never an authorization.
- `templates/role-card.md` — conditional role analysis card.
- `templates/model-evidence-record.json` — fictional field-record example; replace all values.
- `templates/recommendation-report.md` — final report skeleton with per-role rationale.
- `scripts/evidence_store.py` — validate, plan, migrate, and ledger commands.
- `scripts/economics.py` — cost per attempt, expected retry spend, conditional and bounded success.
- `examples/fictional-store.json`, `examples/fictional-report.md` — fictional end-to-end example.
- `evals/README.md` — fictional cases, what they assert, and what they do not test.
- `tests/` — deterministic stdlib regression suite and the baseline comparison probe.
