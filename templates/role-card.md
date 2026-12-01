# Role card: `<role-id>`

Status: draft | accepted · Owner: `<name>` · Updated: `<YYYY-MM-DD>` · Store: `<data-dir>`

> Fill only what changes a model decision. Mark the rest `n/a — <reason>`. A blank field is an open question, not a default.

## Purpose

`<one paragraph: why this role exists, what it receives, what it emits, who consumes it>`

## Success and acceptance

| | |
|---|---|
| Observable success | `<e.g. patch accepted by hidden tests>` |
| Acceptance check | `<who runs what: tests, schema validation, human rubric>` |
| Repair path | `<retry / validator rejection / escalate / human review / rollback>` |
| Error consequence | `<reversible? detected how fast? blast radius?>` |

## Work

| | |
|---|---|
| Prompts and tasks | `<2–3 representative task shapes; input format>` |
| Decisions | `<judgements with alternatives>` |
| Operations | `<mechanical actions: tool calls, edits, retrieval>` |
| Volume | `<calls per task / per day>` |

## Capabilities required

`<tool calling, parallel calls, structured output, vision, code execution, long context, streaming, determinism, fine-tuning, region>`

## Environment supplies (not the model)

`<retrieval, tool execution, sandbox, schema validation and repair, retries, caching, guardrails, moderation, human review>`

## Context workload

Source: `measured from trace <id>, <date>` | `estimated, bound <low>–<high>`

| Input tokens/step | Output tokens/step | Steps/task | Repeated prefix share | Peak context |
|---|---|---|---|---|
| `<n>` | `<n>` | `<n>` | `<0–100%>` | `<n>` |

Notes: `<context grows monotonically / resets per call; notable outliers>`

## Handoff contract

| Direction | Format / schema | Required fields | Failure signal | Repair owner |
|---|---|---|---|---|
| In | `<...>` | `<...>` | `<...>` | `<...>` |
| Out | `<...>` | `<...>` | `<...>` | `<...>` |

## Critical path and interactions

`<upstream, downstream, fan-out/fan-in, blocks a human?, latency budget inherited from position, shared model with other roles>`

## Modes, degradation, epistemic contract

`<may it abstain or ask? must it always answer? may it degrade to a cheaper route? how is uncertainty expressed?>`

## Privacy

| Data class | Residency / retention | Provider logging allowed | Sees secrets or customer data |
|---|---|---|---|
| `<public/internal/confidential/personal/regulated>` | `<...>` | `<yes/no>` | `<yes/no>` |

## Refusal and filtering

| Layer | Applies | Known behaviour | Evidence |
|---|---|---|---|
| Model | `<yes/no>` | `<...>` | `<field id or gap>` |
| Provider | `<yes/no>` | `<...>` | `<field id or gap>` |
| Application | `<yes/no>` | `<...>` | `<field id or gap>` |

Legitimate-but-sensitive tasks the role must handle: `<list or n/a>`
False-refusal evidence: `<field id, date, or "not measured">`

## Applicable metrics

| Metric class | Metric | Why it discriminates this role | Threshold |
|---|---|---|---|
| `<quality_benchmark / price / latency / …>` | `<exact metric name>` | `<...>` | `<pass/fail or ranking>` |

Hard constraints (filter before scoring): `<privacy, region, context, modality, tools, quota, license>`

Route-scoped facts (differ by endpoint, tier, region, or filter settings): `<effective context, reasoning-effort support, cache mode, filter settings — record on the route, not the model>`

Cache plan: `<prefix length and repeated share; whether cache write and cache read prices apply>`

## Open questions

- `<what is unknown, who can answer it, and whether it blocks the recommendation>`
