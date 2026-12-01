# Role analysis

A role is a bundle of work with inputs, decisions, outputs, and an acceptance rule. Model names, personas, and org titles are not roles. Two agents called "researcher" that receive different inputs and are judged differently are two roles even if they share a name; one "senior engineer" that plans, writes, and reviews is three roles behind one label.

Analyze roles before touching model evidence. The output is one role card per role (`../templates/role-card.md`), stored durably next to the evidence store. Fields are conditional: fill what changes a model decision, mark the rest `n/a` with a reason. A role card that forces every field produces noise, and noise gets ignored.

The thirteen blocks below are the analysis surface. Use them as questions, not as a mandatory form.

## 1. Prompts and tasks

Capture the concrete work: what the role is asked, in what form, how often, and at what variety. Note the shape of the prompt (system-only, retrieved context, tool schemas, images, long documents), the expected output shape (prose, patch, JSON, plan, verdict), and two or three representative task descriptions.

Why it matters: prompt shape drives context length and cacheability; output shape drives decoding cost and whether schema adherence is a hard constraint; task variety drives whether a specialized or general model is appropriate. A role that mostly classifies short texts and a role that writes 2,000-line patches are not comparable even if both "use an LLM".

Conditional: skip frequency and variety when the role is a one-off. Never paste private prompts into the durable store; paraphrase and keep the token shape.

## 2. Decisions and operations

List what the role actually decides or does: classify, plan, retrieve, call tools, edit files, review, summarize, route, escalate. Separate decisions from operations. A decision is a judgement with alternatives; an operation is an action with a mechanical contract.

Why it matters: decision-heavy roles need reasoning and calibration evidence; operation-heavy roles need tool-call reliability, structured output, and latency. A role that is 90% mechanical does not become better because a stronger model is available for the 10%.

Conditional: for a purely mechanical role, note "no discretionary decisions" and move on.

## 3. Purpose, inputs, outputs, success

Write one paragraph: why the role exists, what it receives, what it emits, and what the consumer does with it. Then state what "success" means in observable terms — accepted patch, valid JSON, a plan a human approves, a queue item that survives triage.

Why it matters: success definition picks the metric family. A role judged by human approval needs different evidence than one judged by hidden tests. Without it, the comparison defaults to a general leaderboard, which is the wrong instrument.

Conditional: if nobody can state the success test, that is the finding — record it as an open question and do not recommend a model for that role yet.

## 4. Capabilities

List the capabilities the work requires, not the ones that would be nice: tool/function calling and parallel calls, structured output or JSON-schema mode, vision, audio, code execution, long context, multilingual, streaming, determinism controls (temperature, seed), fine-tuning or adapter support, on-premise or region availability.

Why it matters: capabilities are pass/fail filters applied before quality comparison. A model that scores well but cannot emit a strict schema is not a candidate for that role.

Scope note: some capability facts belong to the model (tool calling, modalities), others to the endpoint or route (effective context, output cap, region, reasoning-effort support). Record an endpoint fact on the route record and scope it to that route; recording it at model level asserts it holds for every route, which is often false.

Conditional: mark capabilities the environment supplies instead (a validator can repair JSON; a tool layer can add retrieval). Only the residual capability is a model requirement.

## 5. Model versus environment

Split every requirement into what the model must do and what the surrounding system already does: retrieval, tool execution, sandboxing, schema validation and repair, retries, caching, guardrails, moderation, human review, logging.

Why it matters: teams routinely buy a stronger model to compensate for a missing validator or a bad prompt. If the environment retries and validates, the model only needs to succeed within the retry budget; that changes the metric threshold. Conversely, a role with no repair path needs a model whose first attempt is reliable.

Conditional: when the environment is not fixed yet, record the assumption explicitly and treat it as a dependency for the recommendation.

## 6. Context workload

Estimate per step, and per task where relevant:

- input tokens per step (system prompt + context + tool results);
- output tokens per step;
- number of steps or turns per task;
- Repeated prefix share across steps (what a provider cache could reuse). A measured share belongs to the route and workload where it was measured; reusing it for a different model or route is an explicit assumption with a break-even sensitivity, never a transfer;
- peak context at the worst step;
- whether context grows monotonically (agent loops) or resets (independent calls).

Why it matters: this is the cost and latency model. Token price alone says little; a 20-step loop with a 70% cached prefix can cost a fraction of a single large uncached call at the same list price. Peak context decides whether the role fits the window at all. The repeated prefix share decides the cache-read weight: it must be estimated for every role that loops, including a planner that carries a growing plan across steps.

Conditional: use measured traces when they exist and label them as measured with the trace source and date; otherwise use a bounded range and label it estimated. Do not present an estimate as a measurement.

## 7. Handoff contracts

For each role, state what arrives and what must leave: format and schema, required fields, completeness guarantees, failure signalling ("cannot proceed" vs a plausible wrong answer), idempotency, ordering, and who repairs a rejected handoff.

Why it matters: handoff strictness converts into structured-output and instruction-following requirements, and into cost — a role that must emit a large structured object spends output tokens on structure. Roles in a chain also inherit each other's failure modes; a planner whose output the executor cannot parse has failed even if the planner's prose is excellent.

Conditional: a terminal role with a human reader has a soft contract; say so rather than inventing a schema.

## 8. Error consequences, acceptance, repair

For each failure mode record: what goes wrong, how quickly it is detected, whether it is reversible, blast radius, and the repair path (automatic retry, validator rejection, escalation to a stronger model, human review, rollback).

Acceptance tests belong here too: exact match, structural validity, unit tests, rubric grading, human sign-off, downstream survival. Name the check and who runs it.

Why it matters: consequence severity sets the reliability bar and the justification for spending more per call. A reversible draft needs "usually good"; an irreversible migration needs "verified or refused". Repair cost also decides whether a cheap-first cascade is rational for that role — but only if measured, never by default. Acceptance here is per role; end-to-end success is a conditional chain, not a product of per-role accuracies.

Conditional: for low-stakes drafts, state "errors cheap and visible" and avoid over-engineering.

## 9. Critical path and interactions

Place the role in the flow: upstream dependencies, downstream consumers, fan-out/fan-in, whether it blocks a human, whether it runs per request or in batch, and its share of end-to-end latency.

Why it matters: latency requirements are inherited from position, not chosen. A role on the interactive path needs TTFT and per-step latency evidence; a nightly batch role cares about throughput and cost per task, and may accept a slower, cheaper route. Interactions also expose correlated failure: three roles on the same model fail together when that model degrades.

Conditional: for a standalone role, record "no upstream/downstream dependency" and skip the interaction analysis.

## 10. Optional modes, degradation, epistemic contract

Record what happens when the role cannot do the work well: may it answer with lower confidence, ask a clarifying question, return "insufficient evidence", fall back to a cheaper model, or must it always produce an answer? Define whether uncertainty may be expressed and in what form.

Why it matters: the epistemic contract is a requirement on the model and the prompt. Roles that must abstain need calibration and instruction-following evidence; roles that must always answer need robustness under ambiguity. Degradation policy also defines whether a fallback route is part of the role or an unauthorized change.

Conditional: if the role has no meaningful failure mode (for example, a cosmetic rewrite), say so and skip.

## 11. Privacy

Classify the data the role touches: public, internal, confidential, personal, regulated, secret-bearing. Record residency and retention requirements, whether prompts and outputs may be logged by the provider, whether the role sees credentials or customer records, and whether human review is permitted.

Why it matters: privacy is a pass/fail constraint, not a quality dimension. It eliminates candidates before scoring and may force a self-hosted or region-pinned route. A role that handles secrets cannot be evaluated only on benchmark quality.

Scope note: a training-use or retention statement is a provider policy. When the answer differs by account tier, region, or endpoint, record the variant on the route and scope it there; a provider-scoped record without the provider named is not usable evidence.

Conditional: keep the classification coarse and the evidence safe — store the policy fact and the constraint, never the actual sensitive content.

## 12. Censorship and filtering layers

Refusals and filtering can be introduced at three distinct layers:

- model layer: trained refusal behaviour and safety tuning;
- provider layer: input/output classifiers, account-level policies, region rules, moderation endpoints;
- application layer: your own system prompt, guardrails, allow-lists, human review.

For a role that handles legitimate but sensitive material (security education, medical or legal drafting, fiction with conflict, abuse-analysis data), record which layers apply and what is known about their behaviour. Distinguish "the model refused" from "the provider's filter blocked" from "our own guardrail blocked" — they have different fixes.

Why it matters: a refusal is a functional failure of the role, not a moral footnote. It also is not solved by picking the least-filtered model: unfiltered models can be weaker at instruction-following, less reliable, and unacceptable to the provider's terms.

Scope note: provider filters can be turned on or off per account or per route. A refusal measurement therefore carries the model version, the provider, and — when filter settings differ by route — the route identity. Reusing one route's refusal rate for another route is the same error as reusing a price across tiers.

Conditional: irrelevant for roles that never touch sensitive content — record `n/a` and move on.

## 13. False refusals and the "uncensored" trap

If refusal behaviour matters, measure it on representative legitimate tasks: build a small set of tasks the role must handle, run them, and record the share completed without refusal together with the quality of the answers that were produced. A high completion rate with degraded answers is not a win.

"Uncensored" is not a quality claim. It describes one behaviour and says nothing about reasoning, tool reliability, schema adherence, latency, or availability, and it often correlates with weaker safety and stability. Treat refusal behaviour as one field among many, with its own evidence record and its own freshness.

Conditional: do not build a refusal test set for a role that has no sensitive content; do not reuse someone else's refusal numbers across providers or filter settings.

## Which fields matter for which role

| Role archetype | Usually decisive | Usually irrelevant |
|---|---|---|
| Router / classifier | latency, cost per call, structured output, instruction following | long-context quality, design skill |
| Planner / decomposer | agentic task quality, reasoning, context window, output tokens, cache-read price when the plan is re-sent across steps | TTFT (unless the plan streams to a human) |
| Executor (tools, code) | tool-call reliability, coding quality, structured output, per-step latency, cache-read and cache-write price | design taste, prose style |
| Long-document analyst | long-context retrieval quality, context window, input price, cache-read price | TTFT |
| Reviewer / verifier | reasoning, domain quality, refusal behaviour on legitimate content, determinism | peak throughput |
| Writer / designer | domain quality (writing, UI/design), style control, output price | tool-call reliability |
| Batch enrichment | cost per task, throughput, structured output, rate limits | TTFT, interactivity |

The table is a starting point, not a rule. The role card decides.

A note on agentic cache: there is no role for which cache-read price is categorically irrelevant. A planner that re-sends the system prompt and growing plan across steps pays for cache reads; an executor in a repair loop does too. When the role card estimates a repeated prefix share above zero, collect the cache-read price and the cache-write price and price both in the cost estimate. The field is "small" only after the workload shows it is small, never by assumption.

## Gate before leaving stage 1

- The role is named after work, not a model or a person.
- Purpose, success test, acceptance check, and repair path are written.
- Model requirements are separated from environment provisions.
- Context workload is estimated with a labelled source (trace or bound), including the repeated prefix share that decides cache cost.
- Hard constraints (privacy, region, modality, capability) are listed separately from preferences.
- Every fact that can differ by endpoint, tier, region, or filter setting is marked as route-scoped rather than model-wide.
- Any field left blank is marked `n/a` with a reason, or is an explicit open question.
- If the success test is unknown, the role is marked blocked for recommendation purposes.
