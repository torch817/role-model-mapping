# Recommendation

The deliverable is a decision a human can audit, not a leaderboard. Every role ends in one of three states: a justified choice, a conditional choice tied to a named check, or a HOLD. There is no fourth state called "obviously the best model".

## Order of work

1. Constraints filter. Apply hard constraints before any quality comparison: privacy and residency, modality, context window, tool/structured-output support, region and account availability, quota, license terms, refusal behaviour where the role requires it. Record which candidates each constraint eliminated and why.
2. Role-scoped comparison. For the surviving candidates, compare only the metrics the role card made applicable, from field records with dates, on evidence with the same benchmark identity and unit.
3. Route choice. Decide the route or configuration the role needs: tier, cache strategy, reasoning effort, batch vs interactive, fallback. A single model on a single route is a complete answer. A cascade or fallback is an option to justify with an acceptance-rate estimate, never a default and never a requirement.
4. Team totals. Aggregate cost and latency across roles using the workload estimates, and state the assumptions.
5. Report. Write the per-role chain, the alternatives, the compromises, and the residual unknowns.

One credible candidate per role is enough. Alternatives exist to justify or challenge the choice, not to fill a table.

## Per-role rationale chain

Every role must show this chain explicitly, in this order:

```
requirement  ->  applicable metric + record  ->  choice  ->  rejected alternatives  ->  compromises / unknowns / confidence
```

Example of the shape (values are placeholders, not evidence):

```
Role: patch-executor. Requirement: repository-level edits accepted by hidden tests,
single attempt, p95 step latency under the interactive budget.
Evidence: coding benchmark <name@version>, split <split>, settings <config>,
record <id>, model <model@version>, as_of <date>, confidence <level>;
TTFT record <id> on route <route_id@revision> with settings <...>.
Choice: <model@version> on <route_id@revision> — passes the coding threshold on the
same harness the acceptance test resembles, and its p95 TTFT fits the budget.
Rejected: <alternative> — higher benchmark, but no latency record on this route and
a context write surcharge that doubles the estimated cost at this prefix share.
Compromises: benchmark from a different harness than production; no refusal data.
Confidence: medium. Open: re-measure after the next revision.
```

What makes the chain honest:

- the requirement is quoted from the role card, not invented for the conclusion;
- the metric is named with its benchmark identity components and date;
- the choice states a model version and the route with its settings;
- rejected alternatives are named with the specific reason, not "worse overall";
- compromises and unknowns are listed even when the choice is sound;
- confidence reflects evidence quality, not enthusiasm;
- a derived or calculated citation (`econ:`, `derived:`, a team total) carries its own date or explicitly points to the dated input records it came from. A scenario scope without a date is a missing-date defect, not an exemption.

If the chain cannot be completed for a required link, the role is HOLD.

## Comparing alternatives

Compare only on the role's applicable metrics, on compatible evidence: same benchmark name, version, harness, split, settings, denominator, n, and unit; same route class. When evidence is not compatible, say so and treat the comparison as qualitative. Two values whose benchmark identity contains `unrecorded` components are not comparable, even if both are unrecorded in the same way.

A rejection is legitimate when it names one of:

- a failed hard constraint;
- a materially worse applicable metric with comparable evidence;
- a cost or latency profile that breaks the role's budget;
- missing evidence where the role cannot tolerate unknown risk.

Do not reject a candidate because it is cheaper, older, smaller, or less discussed. Do not choose one because it is newest. A model with two routes is one candidate with two cost/latency profiles; do not list it twice as if it were two models.

## Superlatives and eligible sets

"Fastest", "cheapest", "best", or any similar superlative is admissible only with (a) the metric and its unit, (b) the named eligible set of candidates that were compared, and (c) the evidence dates. Otherwise state the tradeoff: "the lowest median time in this three-candidate comparison" is a fact; "the fastest model" is a claim about a set nobody defined. Never let a rank inside one cohort at one effort stand in for a quality comparison across cohorts.

## Cost and latency thinking

Requirements first, then the cheapest option that satisfies them. Trace-based reasoning beats intuition:

- estimate tokens per step and steps per task from real traces where available;
- split prompt tokens into uncached, cache-read, and cache-write parts, because cache pricing changes the ranking;
- include retries and tool calls, not just model calls, and price retries as extra attempts;
- compute per-role cost, then the team total, as a range.

Use `scripts/economics.py` for the arithmetic rather than mental multiplication: it enforces per-million normalization, the disjoint token split, and the retry sum.

A cheap-first cascade with verification is a legitimate pattern to *evaluate*: it wins when the cheap model's measured acceptance rate is high and the verifier is cheaper than the escalation. It is not a default, and it must not be recommended without an acceptance-rate estimate for this workload. The same applies to fallback chains: an unmeasured fallback is an untested second system.

Do not assume uniform traffic. A planner called once per task and an executor called twenty times have different weights in the total.

## Team totals, cost

| Quantity | How to produce it |
|---|---|
| Cost per task per role | workload estimate × price fields, with cache and retry assumptions, as a currency range |
| Team cost per task | sum over roles, weighted by calls per task |
| Latency on the critical path | sum of the sequential roles; parallel branches take the max |
| Quality risk | which role is the weakest link and what its acceptance rate implies for end-to-end success |
| Sensitivity | the two assumptions that would most change the ranking |

Money terms must stay money: token counts are multiplied by a per-token price, and retry multipliers are dimensionless. Never add a token count to a cost.

## Team success is conditional, not a product

Three roles at 90% each do **not** give 72.9% task success. That number assumes independent failures; roles that share a model, a prompt family, or a provider fail together.

Write one of these, and say which:

1. **Conditional chain** (preferred when joint data exists):

   `P(task) = P(R1) · P(R2 | R1) · P(R3 | R1, R2)`

   Each factor is measured or estimated on the condition that the previous roles succeeded. With correlated roles the conditional probabilities are higher than the marginals, and the product can be far above the independence product.

2. **Fréchet bounds** (when only per-role accuracies are known):

   `max(0, Σp_i − (n − 1)) ≤ P(all) ≤ min(p_i)`

   For 0.90, 0.85, 0.80 the bounds are 0.55–0.80. Report the range and say that the truth depends on dependence between roles.

3. **Independence assumption** (only when you can defend it):

   `P(task) = Π p_i`, labelled explicitly as an assumption with its justification.

Never present the independence product as *the* end-to-end number. Add the repair path separately: with `k` independent attempts per role, a role's effective success is `1 − (1 − p)^k`, which changes the chain inputs rather than the formula.

`python3 scripts/economics.py success --p 0.9 0.85 0.8 --model bounds` prints the bounds; `--model conditional` takes the conditional values in order.

## Confidence and HOLD language

Use these forms; avoid confident prose around weak evidence.

- Chosen: "Recommend `<model@version>` on `<route_id@revision>` for `<role>`. Basis: `<metric>` record `<id>`, as_of `<date>`, confidence `<level>`. Compromise: `<gap>`."
- Conditional: "Recommend `<model@version>` for `<role>` **if** `<named check>` passes; otherwise `<fallback candidate or HOLD>`. The blocking gap is `<field>`."
- HOLD (evidence): "No recommendation for `<role>`. Required `<field>` is missing/stale/conflicting (`<reason>`), and the role's error cost does not permit choosing on unknown risk. To unblock: `<specific source or measurement>`."
- HOLD (route): "No recommendation for `<role>` on `<model>`: several routes serve it and the role did not choose one. Name the route and its settings, then re-plan."

Never write "best model", "optimal", "state of the art" as a conclusion. Name the role, the metric, and the evidence.

A conditional result is complete. "Recommend X for this role if named check Y passes" is a valid final state, not an unfinished one. Do not invent a mandatory independent evaluation, a fixed case count, an external judge, or any gate that neither this skill nor the user's own hard constraints state. The user's stated constraints still apply first; nothing here removes them, and nothing here adds to them.

## Scope and authorization

This work ends at a recommendation. The following need separate, explicit authorization and are out of scope by default:

- changing routing, configuration, or deployed models;
- running paid benchmarks or live probes against providers;
- sending private or customer data to a new provider;
- publishing the report outside the team;
- enabling cascades, fallbacks, or automatic escalation in production.

State in the report what was not done and what would be required to act on it.

If the user separately authorizes applying the recommendation, `deployment-bindings.md` describes the optional role-to-route-to-consumer binding chain and a pre-apply checklist. It is not needed for a recommendation, mandates no alias or deployment target, and grants no permission by itself.

## Optional bookkeeping

Experiment tracking (for example an MLflow server) is optional. If the team already uses one, record the evidence store path, the report, and the decision as artifacts with their dates; do not make the recommendation depend on the tracking system being available. Treat any metric whose definition is not published — for example an unexplained "StR" score — as undefined and exclude it until an exact source defines the computation, units, and denominator.

## Report checklist

- Scope, decision date, and the store location.
- Constraints applied, with eliminated candidates and reasons.
- One row per role: model@version, route@revision (with settings where they matter), decisive requirement, evidence ids with dates, confidence, state (chosen / conditional / HOLD).
- Per-role rationale chain, including rejected alternatives where a comparison was made.
- Benchmark public effort and cohort for every quality value, kept separate from the deployed route effort; no rank presented as a quality score.
- Derived and calculated figures with their own date or explicit dated inputs.
- Any superlative with its metric and named eligible set.
- Team cost and latency with assumptions and ranges; cost breakdown in currency, not tokens.
- End-to-end success with its probability model named, or the Fréchet range.
- Evidence status: reused, re-verified, refreshed, stale, conflicting, missing, quarantined.
- `planned_network_needed` and the collection receipt (or an explicit "collection not observed").
- Compromises, unknowns, and what would change the answer.
- Explicit non-authorization statement.
- If applying was separately authorized: the binding chain and saved-versus-live state, per `deployment-bindings.md`.
- No universal score, no "best model" claim, no number without a source and date.
