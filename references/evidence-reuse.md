# Evidence reuse

The expensive part of role-model mapping is not the recommendation; it is collecting trustworthy numbers. Do it once, store it durably, and re-derive the recommendation from what is already known. A repeat run over an unchanged model set must not touch the network — and the record must show why that is a plan, not a claim about what happened.

## Where the store lives

The store is a user- or project-chosen directory, deliberately outside the immutable skill directory. The skill ships the format and the tooling; it ships no measurements.

- Ask the user or read the project brief for the location; if the project defines an environment variable such as `ROLE_MODEL_DATA_DIR`, use it.
- One store per decision context (team, project, client). Do not merge unrelated projects just because the models overlap: their constraints and privacy classes differ.
- Put the directory under the project's version control if the evidence is shareable; otherwise keep it in a private durable location.
- Record the store location and schema version in the report so the next run can find it.

## Search and import before fetching

1. Look for an existing store; validate it.
2. Search it for the model keys, routes, and fields the roles need.
3. Search the project's artifacts: earlier reports, procurement notes, benchmark exports, trace logs with token counts, incident write-ups about a model, provider invoices.
4. Only then go to the network, and only for the entries the plan marks `refresh`.

Historical artifacts may be imported, but only with provenance: state the source, its date, the revision it refers to, and that it is an import. An imported number is not a fresh measurement, and an undated number is not evidence.

## Store layout

```
<data-dir>/
├── manifest.json                  # store id, schema version, policy overrides, owners
├── models/<model-key>.json        # canonical model identity, model-level fields, routes
├── routes/<route-key>.json        # full route identity, settings, route-level fields
├── roles/<role-id>.md             # role cards from stage 1
├── reports/<date>-<slug>.md       # recommendations, versioned not overwritten
└── cache-ledger.jsonl             # append-only plan decisions and collection receipts
```

A single-file variant is fine for a small team; the helper accepts one JSON document with `models`, `roles`, `quarantine`, `migrations`, and optional `freshness_policy`. The layout matters less than the separation of identities and the append-only history.

A model document holds model-level fields (quality, capability, refusal, provider-scoped privacy) and a `routes` array. Each route holds its own `route_id`, `revision`, `settings` object, and route-level fields (price, latency, availability). Empty `fields` objects are valid: a route can be registered before its first measurement, and the plan will ask for what the role needs.

## Three identities, kept apart

| Identity | Shape | Changes when | Owns |
|---|---|---|---|
| Model | `provider/model-id@version` | provider ships a new revision | quality, capability, refusal fields |
| Route | `route_id@revision` + `settings` object | tier, region, cache mode, reasoning effort, fallback chain change | latency, price tier, availability |
| Benchmark | `{name, version, harness, split, settings, denominator, n}` | the benchmark, harness, split, prompt configuration, denominator, or item count changes | the number's comparability |

Route identity is the whole triple: id, revision, **and** settings. Two records with `route_id=standard` and `revision=r1` but different `settings` are different routes; the validator rejects a duplicate `route_id@revision` that carries two different settings objects. A price that moved because reasoning effort changed is a route change even when the revision string did not move.

Never key a quality field by route, and never key a price by benchmark. Quality is a model-revision fact; the benchmark's `settings` component records the reasoning effort or prompt configuration under which it was measured, which is what makes two quality numbers comparable or not. A model can sit behind several routes: that creates several price and latency records, not several models and never a second quality collection.

## Field-level records

One value per record. Do not store a profile blob; a blob cannot be partially refreshed or partially invalidated.

Required members:

- `field_id` and `class` (one of the seven classes in the freshness table);
- `metric` and `metric_definition` — how the number was produced, in words;
- `value`, `unit`, and `conditions` — the scope in which the value holds;
- `source.url` and `source.revision` — primary source preferred, `local-artifact:` allowed for imports;
- `retrieved` — the date the value was first observed;
- `as_of` — the date the value became true;
- `confidence` — low, medium, high;
- `scope` — the identities the value belongs to (see below);
- optional `verified` and `verified_method` — when and how the value was last re-checked and found unchanged;
- `benchmark` — required for `quality_benchmark`: the full structured identity; a quality record without it is invalid and neither comparable nor rankable (migration quarantines the same shape);
- optional `expires` for a hard end date (promotions, deprecations);
- optional `provenance` — append-only events (`recorded`, `reverified`, `superseded`, `conflict_opened`, `conflict_resolved`, `imported`).

### Scope is mandatory and authoritative

A record declares which identities its value depends on. A change in a declared scope key invalidates the record; a missing mandatory key is a validation error, never a warning. This is the rule that stops "no recorded scope" from being read as "compatible with everything".

| Class | Mandatory scope | May also declare | Lives at |
|---|---|---|---|
| quality_benchmark | `model_version` | — | model level only |
| price | `route` **or** `provider` | the other, `model_version` | route (tier price) or model (provider price) |
| latency | `route` | `provider` | route level only |
| availability | `provider` | `route` | model or route |
| capability_limit | `model_version` | `route` | model, or route for endpoint-specific limits |
| privacy | `provider` | `route` | model, or route for account/region variants |
| refusal | `model_version` **and** `provider` | `route` | model, or route where filters differ |

`route` is an object with all three components:

```json
"scope": {
  "route": {
    "route_id": "standard-serverless",
    "revision": "r1",
    "settings": {"temperature": 0.2, "reasoning_effort": "high"}
  }
}
```

A route-level record must declare `scope.route`, and the `route_id` must match the route it is stored under. Revision and settings may be older than the container: that is preserved history, and the plan reports it as `scope_changed` and refreshes that field. A model-level record may not declare `scope.route`; move it to the route instead.

## Freshness policy

Freshness is per field class, not per model. Defaults used by the helper:

| Class | Default max age | Pinned revision retained | Rationale |
|---|---|---|---|
| quality_benchmark | 180 days | yes | A benchmark on the same pinned revision does not decay with the calendar; it dies on a revision or harness change |
| price | 7 days | no | Prices, cache rules, and promotions change without notice, and with the route tier |
| latency | 30 days | no | Load, region, and routing shift quickly |
| availability | 1 day | no | Quotas, regions, and deprecations can change overnight |
| capability_limit | 90 days | yes | Documented limits move only with revisions |
| privacy | 30 days | no | Policies and contracts change; this is a pass/fail field |
| refusal | 30 days | no | Filters and moderation change independently of the model |

Override per store in `freshness_policy`, or per run with `--policy file.json`. `max_age_days` is a non-negative integer or the string `"unlimited"`; any other value is rejected with exit code 2 before any planning. Thresholds are maintained heuristics, not guarantees: passing the freshness check means "no known reason to refetch", not "still true". Where a contractual or safety-critical decision depends on a field, verify it at the point of decision regardless of age, and record that check.

### Three dates, one age

- `as_of`: when the value became true. A price that has not moved since January still has `as_of` in January.
- `retrieved`: when you first read it from the source.
- `verified`: when you last re-checked the source and found the value unchanged, with `verified_method` saying how.

Freshness runs from `last_checked = max(retrieved, verified)`. Re-checking a source and leaving the value alone does **not** move `as_of`; it moves `verified`, and the plan reports the reuse reason as `reverified`. A value whose last successful check is older than the class limit is stale even if `as_of` happens to be recent. Any of the three dates later than the decision date makes the record `future_dated`: a value cannot be observed after the decision.

Pinned-revision retention applies only when the record's `scope.model_version` equals the model's current version. A benchmark from an older revision is not retained; it is stale by scope.

## Plan, then collect

```bash
python3 scripts/evidence_store.py validate <store>.json
python3 scripts/evidence_store.py plan <store>.json --as-of YYYY-MM-DD \
    --generated-at "<ISO timestamp>" [--role ID]... [--offline] [--policy file.json]
```

`--generated-at` is optional and explicit. Planning never reads the clock by itself, so omitting it preserves byte-identical repeat runs, but the plan then cannot prove that collection started after it was written. Pass the time you actually create the plan artifact.

The plan classifies every required (model, route, field) entry:

| Bucket | Meaning | Action |
|---|---|---|
| reuse | fresh, re-verified, pinned, or unlimited by policy | cite it; do not fetch |
| refresh | missing, stale, expired, scope-changed, future-dated, or conflicting | fetch exactly these entries |
| hold | offline and unresolvable, or a route choice that the role did not make | carry into the recommendation as HOLD |
| conflicts | two or more incompatible records for the same field | resolve from a primary source or keep the conflict visible |

Rules the plan enforces:

- A value dated after `--as-of` is never fresh: it is classified `future_dated` and refreshed, or held when offline.
- A record without its mandatory scope is rejected at validation; the plan never guesses compatibility for it.
- A field needed by three roles appears once, with all three role ids attached. Collection is deduplicated; citation is not.
- A model with several routes is planned per selected route for price and latency, and once for quality. If a role names no route and more than one serves the model, the affected fields are `hold` with reason `route_selection_required` instead of a guess.
- Only `refresh` entries justify network access. `planned_network_needed` is true only when the refresh list is non-empty.
- A receipt field outside `refresh` is a violation whether or not the plan needed network. The legacy `unplanned_collection` flag keeps its old meaning (calls made when the plan expected none); it is not the only finding.
- Plan-first requires both a persisted plan time and a recorded collection start. An end time alone, a date-only timestamp, or a missing plan time leaves the order `unknown`.
- `--offline` never converts an unknown into a known: stale, missing, and conflicting fields become holds, and the caller must present a conditional recommendation or HOLD.
- The same input and `--as-of` produce byte-identical output; repeated runs are comparable.
- Conflicts are listed even when the field is also scheduled for refresh; the competing records travel with the plan.

## Targeted refresh

For each refresh entry, fetch the smallest thing that settles it:

1. Open the field's existing source; if unchanged, set `verified` to the check date and `verified_method`, keep `as_of` and `value`, and append a `reverified` provenance event.
2. If changed, write a new record with the new value, source revision, and dates — append; do not edit the old one away.
3. If the source is gone, look for a primary replacement; if none, mark the field `stale` in the report rather than guessing.
4. If a new model revision appeared, refresh only fields whose scope declares `model_version`. Prices, privacy, and availability do not automatically expire because the weights changed.
5. If the route changed (tier, region, cache mode, reasoning effort), refresh only records scoped to that route.

Never re-collect the whole model because one field moved. That is the failure this skill exists to prevent.

## Conflicts and provenance

- Keep competing values side by side, each with its own source and dates, and surface the conflict in the plan and the report.
- Resolve by source authority (primary documentation over secondary commentary), then by date, then by conditions matching the role. Record which rule was used.
- Append provenance events with a date and a one-line reason. Never silently overwrite; write the correction and mark the old record `superseded` with the reason.

## Cache decision ledger and collection receipt

Append one line per run to `cache-ledger.jsonl`:

```json
{"run": "<id>", "plan_schema": "role-model-refresh-plan/v2", "as_of": "<date>",
 "plan_provenance": {"generated_at": "<ISO timestamp>"},
 "planned_network_needed": false, "collection_receipt": null,
 "plan_chronology": "not_observed", "plan_compliance": "unknown",
 "reuse": 0, "refresh": 0, "hold": 0, "conflicts": 0, "roles": ["<role-id>"]}
```

Generate it from the plan instead of writing counts by hand:

```bash
python3 scripts/evidence_store.py plan <store>.json --as-of <date> > plan.json
python3 scripts/evidence_store.py ledger <data-dir>/cache-ledger.jsonl --plan plan.json --run-id <id> \
    [--receipt <data-dir>/receipts/<id>.json] [--note "why anything was collected"]
```

`planned_network_needed` is a property of the plan. It is **not** evidence that no request was made: the same plan is produced whether or not the agent made extra calls. Only a receipt describes observed collection:

```json
{"schema": "role-model-collection-receipt/v1",
 "started_at": "2026-03-10T14:00:30Z",
 "observed_at": "2026-03-10T14:04:50Z",
 "ended_at": "2026-03-10T14:04:50Z",
 "network_calls": 0,
 "method": "read the local procurement note; no HTTP",
 "fields": []}
```

- `fields` lists the plan `entry_id` values that were collected.
- `network_calls` is the observed count. Zero calls with a non-empty `fields` list is rejected as a contradiction.
- `started_at` is when collection began; `observed_at` is when it was observed to finish, and `ended_at` optionally records the end separately. All three accept a date or an ISO timestamp, but a date alone cannot order events within that day.
- When a receipt reports calls but the plan expected none, the ledger records `unplanned_collection: true`; treat that as a finding about the run, not a harmless detail.
- When a receipt reports a field outside the plan's `refresh` list, the ledger records `unplanned_fields_outside_plan: true` and a `receipt_fields_outside_plan` violation, even if `planned_network_needed` was true. That is the case the legacy flag alone misses.
- The ledger also emits `plan_chronology` (`plan_first`, `collection_before_plan`, `collection_straddles_plan`, `unknown`, `not_observed`) and `plan_compliance` (`met`, `violated`, `unknown`). `met` requires a receipt that started after the persisted plan time and collected nothing outside `refresh`. No receipt, an unrecorded start, or a date-only timestamp is `unknown`.
- A receipt is an operator attestation, not telemetry. Timestamps are untrusted input: they can be wrong or edited and are not tamper-proof. If a trace or proxy log exists, cite it alongside.

The command refuses a duplicate run id, so a retried run cannot silently double-count its decisions.

## Repeat-run proof

1. Run the plan for the roles and date.
2. Execute only the refresh list, writing a receipt as you go: record the start, the end, the calls, and the collected plan entry ids.
3. Re-run the plan with the same `--as-of` (or the next day for volatile classes) and confirm:
   - previously reused fields are still reused;
   - only the refreshed fields changed;
   - `planned_network_needed` is false when nothing is stale;
   - `shared_across_roles` shows fields collected once and cited many times.
4. Append the ledger entry with the receipt.

If the second run asks for the same fields again, the write path is wrong: the refreshed record probably lacks scope, carries an old verification date, or was written under a different model or route key. If the ledger has no receipt, say "the plan required no collection", never "the run fetched nothing".

## Evidence cache versus provider token cache

Two unrelated caches share the word "cache":

- evidence cache: your durable records of what is true about models; measured in days and sources;
- provider prompt cache: the provider reusing a repeated prefix inside a request; measured in tokens and TTL.

A provider's cached-token discount is an input to the cost calculation (`scripts/economics.py` prices cached and uncached input separately). It is not evidence about quality, and a cache hit is not a re-verification of a price.

## Migrating a v1 store

`role-model-evidence-store/v1` is not planned directly. Validation refuses it with the migration command; the conversion is explicit so no old value is silently reinterpreted.

```bash
python3 scripts/evidence_store.py migrate old-v1.json --out new-v2.json --at 2026-03-10
```

The migration maps:

| v1 | v2 |
|---|---|
| `model.route` object | one entry in `model.routes` |
| free-text `route.settings` | `settings: {"legacy_descriptor": "<original text>"}` |
| `scope.route_revision` | `scope.route` with the full identity |
| field with `invalidated_by` | plain `scope`; the key is dropped because scope is authoritative |
| quality `benchmark` with four keys | same object plus `split`, `settings`, `denominator` set to `"unrecorded"` |
| record whose scope cannot be bound (no provider for privacy, no route for latency, mismatched revision) | moved to `quarantine` with the original record and a reason |
| — | a `migrations` log entry with date, counts, and notes |

Quarantined records are preserved, counted, and reported by the plan summary; they are not usable evidence until someone re-scopes or refreshes them. `"unrecorded"` benchmark components never count as a match, so migrated quality values stay unranked until the identity is refreshed.

## Safety of the store

- Store extracted facts: values, units, definitions, dates, links, conditions.
- Never store API keys, tokens, cookies, private prompts, customer records, or full transcripts. The validator rejects credential-shaped strings; that check is a backstop, not permission to be careless.
- Redact a source quote to the minimum needed to justify a value.
- If a field's evidence can only be justified by private data, record the conclusion and the access path, not the data.

## Schema evolution

Bump the store schema when a required member changes, and migrate through the command rather than editing records by hand. Keep old records readable, record the migration in the store, and do not reinterpret a value under new rules: if a rule change makes old values incomparable, quarantine them or mark them for refresh instead.
