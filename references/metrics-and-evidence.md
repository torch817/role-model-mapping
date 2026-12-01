# Metrics and evidence

Metrics are decision instruments, not a scoreboard. Select the few that discriminate the role's work, define them exactly, and record where each number came from. A metric that cannot change the choice for this role should not be collected.

## Selection order

1. Start from the role card's hard constraints and success test.
2. Pick one or two quality metrics that resemble the acceptance test.
3. Add the latency metric that the role's position actually requires.
4. Add the cost fields that the workload actually consumes, including cache reads and cache writes when the loop reuses a prefix.
5. Add constraint and reliability fields that can eliminate a candidate.
6. Stop. Every extra field is collection and maintenance cost.

## Quality evidence families

Use several independent families; never collapse them into one number.

| Family | What it measures | Strengths | Limits |
|---|---|---|---|
| Preference arena (pairwise human votes) | General preference, style, helpfulness | Large volume, independent of vendor, tracks releases | Reflects presentation and verbosity, not tool reliability; no harness, no reproducibility; domain-blind |
| Composite index (multi-benchmark aggregate) | Broad capability snapshot | Comparable across many models, regularly updated | Aggregate hides per-task results; weights are editorial; version and harness changes break comparability |
| Task-specific benchmarks | One capability under a fixed harness | Closest to a real acceptance test; reproducible | Narrow, contamination-prone, sensitive to harness, split, and prompt format; often lags releases |
| Provider-published evals | Vendor's own best cases | Fast, detailed, often per-revision | Selection bias, tuned prompts, undisclosed harness; treat as marketing until independently reproduced |
| Your own traces and acceptance records | The work you actually run | Directly relevant, measures your prompts and tools | Small n, selection bias, expensive, only exists after deployment |

Rule: a number is comparable to another number only from the same family, benchmark version, harness, split, prompt/settings configuration, denominator, and unit. Cross-family comparison is a judgement, not arithmetic. Record all seven benchmark identity components in the structured object; a partial identity is `unknown`, never "close enough".

Public effort and cohort are part of that identity. In `benchmark.settings`, record the effort label the score was published under (`public_effort=default`, `public_effort=max`, or the publisher's label), a cohort label when the source ranks a specific set (`cohort=<label>`), and the prompt and tool configuration. Cohort belongs in the settings component rather than a prose note, because the planner groups on identity components only. The deployed effort is a route setting, not a benchmark setting: a public max-effort score does not describe a default-effort route, and the two must be quoted separately. A published rank is a position inside one cohort at one date, not a quality value — never store it as a `quality_benchmark` value, and never compare ranks from different cohorts or efforts. The planner groups reused values by full identity; groups that differ in any component, including effort or cohort, are not rankable against each other.

## Domain quality

Record domain scores separately, with the benchmark name attached:

- coding: repository-level patch tasks, unit-test pass rate, edit correctness;
- agentic / tool use: multi-step tasks with tools, success under retries, tool-call validity;
- reasoning: multi-step quantitative or logical items, with and without tools;
- design / frontend: rendered-output quality, layout and interaction judgement;
- writing: rubric-graded prose, instruction adherence, tone control;
- extraction / structured output: schema validity, field accuracy;
- long context: retrieval and reasoning over large inputs at stated lengths;
- multilingual: quality in the target language, not only English;
- safety / refusal: behaviour on legitimate sensitive tasks and on disallowed ones, measured separately.

A model that leads one row and trails another is normal. The role decides which row matters.

## Latency and throughput: define the metric

These are different measurements; never write "fast" without naming one.

| Metric | Definition to record | Typical unit |
|---|---|---|
| TTFT | Request sent → first output token received, streaming, at a stated prompt length, region, and load | ms, p50/p95 |
| Output speed | Output tokens ÷ generation window (exclude queueing and tool time) | tokens/s |
| End-to-end latency | Request sent → final token received, including queueing | ms, p50/p95 |
| Time per task | Task start → accepted result, including all steps, tool calls, retries, and queueing | s or min |
| Throughput | Accepted tasks or output tokens per wall-clock unit under a stated concurrency | tasks/min, tokens/s |

Record whether the figure includes queueing, whether it is p50 or p95, the prompt and output lengths, the region, the time window, and the concurrency. A p50 TTFT at 2k tokens does not predict a p95 at 100k tokens. Latency is a route fact: store it on the route record with the route's full scope.

## Failure rates and availability observations

A bare "78% failures" is not a metric. When reading error or availability counters, record:

- the logical route or alias the counter belongs to (if the runtime uses one), not only the model name;
- the exact window and the read cutoff — when the data was pulled;
- numerator and denominator, plus the unit (requests, attempts, tasks);
- consecutive time strata, so a burst inside an otherwise healthy period stays visible;
- the outcome definition (what counts as an error, retry, or refusal) and where it was observed.

If successes keep accruing while the error window is frozen, say so: a live denominator paired with a stale error count inflates the rate. Two figures for the same metric from different windows are a conflict to present side by side, not an average.

## Cost: published versus calculated

Keep these as separate fields, because they answer different questions.

**Published cost or tokens per task**: a vendor or third party states the average tokens or cost for a named task under named conditions. Record the task definition, step count, cache assumptions, and date. It is a claim about their workload, not yours.

**Calculated local economics**: your own estimate from the role's workload. The formula is dimensional, so keep the units in the expression:

```
cost_per_attempt =
      (uncached_input_tokens  / 1_000_000) × input_price_per_mtok
    + (cache_read_tokens      / 1_000_000) × cache_read_price_per_mtok
    + (cache_write_tokens     / 1_000_000) × cache_write_price_per_mtok
    + (billed_output_tokens   / 1_000_000) × output_price_per_mtok
    + (separate_reasoning_tokens / 1_000_000) × reasoning_price_per_mtok   # only when billed separately
```

Rules that make it correct:

- Prices are quoted per million tokens; divide the token count by 1,000,000 before multiplying, or divide the price by 1,000,000 and multiply by tokens. State which convention the workload file uses (`per_mtok`, `per_1k`, `per_token`).
- `uncached_input_tokens`, `cache_read_tokens`, and `cache_write_tokens` are a **disjoint partition** of the prompt. Never add a combined prompt total to a category: a total plus a breakdown double-counts.
- `billed_output_tokens` is what the provider bills as completion. If reasoning tokens are inside that count, do not add them again. If the provider bills reasoning separately, record `separate_reasoning_tokens` and a reasoning price instead. Adding both is a double bill.
- Cache writes are charged once when the prefix is written; cache reads are charged per subsequent use. A loop that never reuses the prefix should not be credited with cache-read savings.
- Retries cost money. If a role succeeds with probability `p` and may attempt at most `K` times, with each retry re-sending the full prompt at the same price:

  `expected_cost = cost_per_attempt × Σ(k=0..K-1) (1-p)^k = cost_per_attempt × (1 - (1-p)^K) / p`

  The sum is dimensionless, so the result stays in currency. A retry that reuses the cached prefix is cheaper than this formula; record that as a separate scenario rather than assuming it.
- Tool, retrieval, and infrastructure charges are a separate money term, not tokens.
- Report a range from low/high price and token assumptions rather than a single false-precision number.

`scripts/economics.py` implements exactly these rules and refuses overlapping input totals, a missing price for a used category, an unknown unit, and reasoning that would be billed twice:

```bash
python3 scripts/economics.py cost --workload workload.json
```

Fictional worked example: 6,000 uncached + 18,000 cache-read input tokens at 0.45 and 0.045 per million, 3,000 output tokens at 1.8 per million, acceptance 0.80, at most two attempts.

```
per attempt = 0.0027 + 0.00081 + 0.0054 = 0.00891 USD
expected    = 0.00891 × (1 - 0.2²) / 0.8 = 0.00891 × 1.2 = 0.010692 USD
```

Published and calculated figures may legitimately differ by an order of magnitude; if they do, that is the finding, not an error to hide.

### Catalog, account, and invoice are different prices

Three price statements answer different questions, with different scope and dates:

- **Catalog or list price** — the provider's published page for a named route tier. Best for cross-candidate comparison; it may exclude negotiated or account-level terms.
- **Account or platform accounting** — what a routing layer or billing console records for your traffic, possibly with manual overrides. It is measured consumption, not the provider's contract.
- **Invoice or contract price** — what is actually billed under an agreement, with volume tiers, credits, minimums, and effective dates.

Never cite one as another. An accounting row of zero does not prove a contract price of zero: until a contract or invoice is seen, the invoice price is unknown. Record the level, source, route scope, and date on each price field, and keep all three when the decision depends on spend.

### Cache share is route-bound

A measured cache-hit share belongs to the route and workload where it was measured. Transferring it to another model or route is an assumption, not a measurement: state it, show the break-even share where the ranking flips, and give the cost range on both sides. Provider prompt-cache pricing can reorder candidates at plausible shares; it is still not evidence about quality, and a cache hit is not a re-verification of a price.

## Price fields

Record each separately, with conditions, and name its level (catalog, account accounting, or invoice):

- input price per 1M uncached tokens;
- cache read price per 1M cached input tokens;
- cache write / cache storage price per 1M tokens written, and whether it is charged once or per turn;
- output price per 1M tokens;
- reasoning or "thinking" token treatment (billed as output, separately priced, or hidden);
- batch or offline tier discount and its turnaround;
- long-context surcharge thresholds;
- minimum spend, committed throughput, or subscription quota;
- what makes a cache hit possible (prefix length, TTL, explicit cache API, account tier).

A price without these conditions is not comparable to another price. Two providers can both say "0.5 per million input tokens" and differ several-fold at a 60% cache hit rate. Price records belong to a route; the route's settings decide the tier and cache mode.

## Constraints and reliability

Collect as facts, not adjectives:

- context window (documented, and effective for the endpoint);
- supported modalities and file types;
- tool/function calling behaviour, parallel calls, streaming with tools;
- structured output mode and schema strictness;
- determinism controls (temperature, seed, version pinning);
- rate limits and quota model (requests/min, tokens/min, concurrency);
- availability: region, endpoint class, uptime history or SLA, deprecation notice period;
- data retention and training-use policy;
- known failure modes (truncation, tool-call loops, schema drift, language fallback).

## Provenance record

Every field record carries, at minimum:

- exact model identity: provider, model id, and version or dated snapshot;
- full route identity when the value is route-scoped: `route_id`, `revision`, and the settings object;
- benchmark or measurement identity: name, version, harness, split, settings, denominator, n (for quality fields, in the structured `benchmark` object);
- method: how the number was produced (human vote, automated tests, vendor claim);
- units and denominator;
- dates: when the value became true (`as_of`), when it was first observed (`retrieved`), and when it was last re-checked unchanged (`verified`, with `verified_method`);
- source URL and revision identifier;
- conditions that limit applicability;
- uncertainty or variance where published;
- confidence (see below).

## Confidence rubric

| Level | Meaning |
|---|---|
| high | Primary source, exact revision and route, reproducible method, recently checked or pinned, conditions match the role |
| medium | Credible source, minor version ambiguity, or conditions differ slightly from the role |
| low | Aggregated, undated, vendor-selected, small n, or conditions materially differ |

Low confidence evidence may still be used, but the recommendation must say so and must not present the choice as settled.

## Anti-patterns

- Averaging a coding benchmark, a chat preference score, and a price into one "value" number.
- Comparing a vendor's self-reported score with an independent harness score and treating the gap as model improvement.
- Using a family-level score for a specific dated revision.
- Treating a missing metric as a low score. Missing evidence is unknown, and unknown is a reason to hold, not to rank last.
- Quoting tokens per task without the task definition or step count.
- Quoting a price without route, cache, and batch conditions.
- Adding a prompt total and its own breakdown, or reasoning tokens twice.
- Reporting a mean without n, variance, or date.

## Refresh triggers by class

| Class | Refreshes when | Notes |
|---|---|---|
| quality_benchmark | benchmark version, harness, split, settings, or denominator changes; model revision changes | A benchmark on the same pinned revision stays valid |
| price | pricing page or route tier changes, promotion ends, cache policy changes, route settings change | Short shelf life; route identity includes settings |
| latency | route, region, or provider load profile changes | Fastest-moving quality-adjacent field |
| availability | quota, region, endpoint class, deprecation | Can invalidate a whole candidate |
| capability_limit | model revision or endpoint change | Documented limits move with releases |
| privacy | policy or contract change | Pass/fail constraint |
| refusal | model, provider filters, route filter settings, or application guardrails change | Measure per layer, not in aggregate |
