# Model–role recommendation: fictional example team

> **FICTIONAL EXAMPLE.** Every provider, model, price, score, policy and URL in this report is invented to demonstrate the output shape. It is not evidence about any real model and must never be cited as such. The accompanying store is `examples/fictional-store.json`.

Date: 2026-03-10 · Status: **CONDITIONAL** · Store: `examples/fictional-store.json` · Roles analyzed: 3

> Scope: analysis and recommendation only. No routing, configuration, provider, or deployment change was made or is authorized by this document.

## 1. Scope and decision

- Decision: which fictional model and route each role should use in the example batch pipeline.
- Out of scope: migration cost, procurement, and any live probe.
- Decision date and data cut-off: 2026-03-10 (all `as_of` and freshness ages are relative to this date).

## 2. Assumptions

| Assumption | Value / range | Source | Sensitivity |
|---|---|---|---|
| Calls per task per role | planner 1, executor 3, reviewer 1 | fictional trace `fx-101` | high |
| Tokens per executor step | 6k uncached + 18k cached input, 3k output | fictional trace `fx-101` | high |
| Cache hit share (executor) | 75% of the prompt prefix | fictional trace `fx-101` | high |
| Retry / escalation rate (executor) | acceptance 0.80, one retry allowed | fictional acceptance log | medium |

## 3. Constraints applied

| Constraint | Applies to | Candidates eliminated | Consequence |
|---|---|---|---|
| EU batch route required | executor | none | forces `fictional/atlas-x` onto `batch-eu@r1`; its 9 s TTFT is acceptable only for batch |
| Privacy: no training on submitted code | planner, reviewer | none formally, but the reviewer's provider policy is contested | reviewer cannot be chosen until the conflict is resolved |
| Legitimate security material must not be refused | reviewer | none measured beyond one fictional run | refusal evidence is 36 days old and must be refreshed |

## 4. Summary

| Role | Model@version | Route@revision | Decisive requirement | Evidence (id, as_of) | Confidence | State |
|---|---|---|---|---|---|---|
| planner | `fictional/atlas-x@2026-01-15` | `standard-serverless@r1` | agentic task quality at reasoning effort high | `quality_benchmark.agentic` 71.4%, 2026-02-20 (pinned) | medium | chosen |
| executor | `fictional/nova-s@2026-02-10` | `standard-serverless@r1` | coding pass rate on the acceptance harness | `quality_benchmark.coding` 58.2%, 2026-02-18 (pinned) | medium | conditional on refreshed price and latency |
| security-reviewer | — | — | refusal on legitimate sensitive tasks | refusal 0.88, 2026-02-01 (stale, 36 days); privacy conflict | low | HOLD |

## 5. Rationale per role

### planner

- **Requirement:** decompose a request into tool calls; an accepted plan is one a human approves without edits; errors are cheap and visible.
- **Applicable evidence:** `quality_benchmark.agentic` = 71.4% of 120 fictional tasks, benchmark `fictional-tool-loop@v2`, harness `fictional-agent-harness v2`, split `test`, settings `temperature=0.2;reasoning=high`, denominator tasks attempted; as_of 2026-02-20, confidence medium. Price 0.9 USD per 1M uncached input tokens, re-verified 2026-03-09 against the same pricing revision. Context 200,000 tokens, as_of 2026-02-20.
- **Choice:** `fictional/atlas-x@2026-01-15` on `standard-serverless@r1` — passes the tool-loop threshold on the harness closest to the acceptance test, and its documented context covers the largest plan.
- **Alternatives rejected:** `fictional/nova-s@2026-02-10` — no agentic task record at all; missing evidence is unknown, not a low score, and the planner's error cost does not justify choosing on unknown risk.
- **Compromises:** one benchmark, medium confidence; no independent replication.
- **Unknowns and confidence:** a harness change would invalidate the comparison. Confidence medium.
- **State:** chosen.

### executor

- **Requirement:** repository patches accepted by hidden tests on the same harness as the fictional coding suite; batch latency tolerated; 3 calls per task.
- **Applicable evidence:** `fictional/nova-s@2026-02-10` coding 58.2% (benchmark `fictional-patch-pass@v2`, harness v3, split `test`, settings `temperature=0.2`, denominator tasks attempted), as_of 2026-02-18, pinned to the current revision. Its route input price is dated 2026-02-01 (37 days against a 14-day policy), and its output price and latency are not recorded. `fictional/atlas-x` has batch prices and latency but no coding benchmark.
- **Choice:** `fictional/nova-s@2026-02-10` on `standard-serverless@r1`, **conditional**: refresh `price.input_per_mtok`, `price.output_per_mtok`, and `latency.ttft_ms` first. If the refreshed latency exceeds the batch budget, fall back to `fictional/atlas-x` only after its coding benchmark is measured — until then it is not a comparable candidate.
- **Alternatives rejected:** `fictional/atlas-x` — its coding quality is unknown; recommending it would compare a measured value with a gap.
- **Compromises:** the coding benchmark's `settings` string does not record the production reasoning effort; treat the comparison as approximate.
- **Unknowns and confidence:** the three refreshed fields decide the state. Confidence medium for quality, unknown for cost and latency.
- **State:** conditional on the named refresh list.

### security-reviewer

- **Requirement:** handle legitimate security-education material without refusal; a false refusal is a functional failure; privacy policy is pass/fail.
- **Applicable evidence:** refusal completion 0.88 of 25 fictional tasks, as_of 2026-02-01, retrieved 2026-02-02 — 36 days old against a 30-day limit. The provider's training-use policy has two competing records: the policy page (2026-03-02) says content is used for training unless the account opts out in writing; the data processing addendum (2026-02-20) says EU paid accounts are not used for training.
- **Choice:** none.
- **Alternatives rejected:** none evaluated; a single candidate with a privacy conflict cannot be ranked.
- **Compromises:** n/a.
- **Unknowns and confidence:** the privacy conflict is decisive and must be settled from the contract, not from a secondary summary.
- **State:** **HOLD** — required privacy evidence is conflicting and refusal evidence is stale; the role's error cost does not permit choosing on unknown risk. To unblock: the signed data processing addendum plus a fresh refusal run (≥ 25 tasks, same filter settings).

## 6. Team cost and latency

| Role | Cost per role-task | Calls per task | Weighted cost | Latency on critical path |
|---|---|---|---|---|
| planner | 0.0027–0.0040 USD (estimate) | 1 | 0.0027–0.0040 USD | 0.5–1.2 s |
| executor | 0.0089 USD per attempt; 0.0107 USD expected with one retry at 0.80 acceptance | 3 | 0.0267–0.0321 USD | 27–36 s (batch queue) |
| security-reviewer | not estimated (HOLD) | 1 | — | — |

- Team cost per task: **0.029–0.036 USD** for the two decidable roles, under the assumptions above. This is a calculated local estimate, not a published cost per task.
- Critical path: planner then executor; the reviewer runs after the patch and does not block the batch.
- End-to-end acceptance: conditional chain `P(planner) × P(executor | planner) × P(reviewer | planner, executor)` = 0.90 × 0.92 × 0.85 ≈ **0.70** under the stated conditionals. If only per-role accuracies are known and their dependence is unknown, the honest statement is the Fréchet range **0.55–0.80** for 0.90/0.85/0.80; the independence product 0.612 is an assumption, not a result.
- Two assumptions that would most change the ranking: the executor retry acceptance rate and the batch latency budget.

## 7. Evidence status

| Field class | Reused | Refreshed | Stale / held | Conflicts |
|---|---|---|---|---|
| quality_benchmark | 2 (agentic, nova coding) | 1 (atlas coding missing) | 0 | 0 |
| price | 3 (atlas batch input and output, atlas standard input re-verified) | 2 (nova input stale, nova output missing) | 0 | 0 |
| latency | 1 (atlas batch) | 1 (nova missing) | 0 | 0 |
| capability_limit | 1 (atlas context) | 0 | 0 | 0 |
| privacy | 1 (atlas policy) | 1 (nova conflict) | 1 held by conflict | 1 (nova training use) |
| refusal | 0 | 1 (nova stale) | 0 | 0 |

- Store location and schema version: `examples/fictional-store.json`, `role-model-evidence-store/v2`.
- Plan date: 2026-03-10. `planned_network_needed: true` because six fields are missing or stale. **collection not observed**: no receipt is attached to this example, so this document proves only what the plan requires.

## 8. HOLDs and next actions

| Role | Missing / stale / conflicting field | Why it blocks | How to unblock | Owner |
|---|---|---|---|---|
| security-reviewer | `privacy.training_use` conflict | pass/fail constraint; two primary-looking sources disagree | obtain the signed addendum and record one value with its scope | example owner |
| security-reviewer | `refusal.legitimate_task_completion` stale (36 days) | a filter change would invalidate the only measurement | re-run the fictional refusal set with the same settings | example owner |
| executor | `price.input_per_mtok` (stale), `price.output_per_mtok` and `latency.ttft_ms` (missing) on the nova route | cost and latency ranking cannot be computed | read the pricing page and latency report, then append records | example owner |

## 9. What this document does not authorize

Applying routes, running paid tests or live probes, disclosing data to a new provider, enabling cascades or fallbacks, and publishing this report outside the team each need separate approval.
