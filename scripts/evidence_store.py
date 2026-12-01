#!/usr/bin/env python3
"""Validate a role-model evidence store and plan a targeted refresh.

Deterministic, standard-library only. The store format, scope rules and
freshness semantics are described in ../references/evidence-reuse.md.

Usage:
    evidence_store.py validate STORE.json [--strict]
    evidence_store.py plan STORE.json --as-of YYYY-MM-DD [--role ID ...]
                        [--offline] [--policy POLICY.json]
                        [--generated-at TIMESTAMP] [--generated-by LABEL]
    evidence_store.py ledger LEDGER.jsonl --plan PLAN.json --run-id ID
                        [--note TEXT] [--receipt RECEIPT.json]
    evidence_store.py migrate STORE_V1.json --out STORE_V2.json --at YYYY-MM-DD

Exit codes:
    0  valid store / plan produced / ledger appended / migration written
    2  invalid store, invalid arguments, or an unmigratable input

The plan reports what a run WOULD need from the network
(``planned_network_needed``). It never observes collection: only a
``collection_receipt`` supplied to the ledger does, and even that is an
operator attestation.
"""

from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import re
import sys
from pathlib import Path

SCHEMA_STORE = "role-model-evidence-store/v2"
SCHEMA_STORE_V1 = "role-model-evidence-store/v1"
SCHEMA_PLAN = "role-model-refresh-plan/v2"
SCHEMA_RECEIPT = "role-model-collection-receipt/v1"

FIELD_CLASSES = (
    "quality_benchmark",
    "price",
    "latency",
    "availability",
    "capability_limit",
    "privacy",
    "refusal",
)

BENCHMARK_KEYS = ("name", "version", "harness", "split", "settings", "denominator", "n")
UNRECORDED = "unrecorded"

# Mandatory scope, per class: each inner tuple is a group of alternatives and
# at least one member of every group must be declared. Unknown scope is not
# compatibility, so these are validation errors, never warnings.
REQUIRED_SCOPE = {
    "quality_benchmark": (("model_version",),),
    "price": (("route", "provider"),),
    "latency": (("route",),),
    "availability": (("provider",),),
    "capability_limit": (("model_version",),),
    "privacy": (("provider",),),
    "refusal": (("model_version",), ("provider",)),
}

# Scope keys a class may declare. Declaring a key makes the value invalid when
# that identity changes, so capability/privacy/refusal can opt into route scope.
ALLOWED_SCOPE = {
    "quality_benchmark": {"model_version"},
    "price": {"route", "provider", "model_version"},
    "latency": {"route", "provider", "model_version"},
    "availability": {"provider", "route"},
    "capability_limit": {"model_version", "route"},
    "privacy": {"provider", "route"},
    "refusal": {"model_version", "provider", "route"},
}

MODEL_LEVEL_ONLY = {"quality_benchmark"}
ROUTE_LEVEL_ONLY = {"latency"}

# Defaults are heuristics, configurable per store or per invocation. They are
# not guarantees that a value is still true.
DEFAULT_POLICY = {
    "quality_benchmark": {"max_age_days": 180, "pinned_ok": True},
    "price": {"max_age_days": 7, "pinned_ok": False},
    "latency": {"max_age_days": 30, "pinned_ok": False},
    "availability": {"max_age_days": 1, "pinned_ok": False},
    "capability_limit": {"max_age_days": 90, "pinned_ok": True},
    "privacy": {"max_age_days": 30, "pinned_ok": False},
    "refusal": {"max_age_days": 30, "pinned_ok": False},
}

POLICY_KEYS = {"max_age_days", "pinned_ok"}
UNLIMITED = "unlimited"

CONFIDENCE = ("low", "medium", "high")
PROVENANCE_EVENTS = ("recorded", "reverified", "superseded", "conflict_opened", "conflict_resolved", "imported")
PLAN_PROVENANCE_KEYS = {"generated_at", "generated_by", "note"}
RECEIPT_KEYS = {"schema", "observed_at", "network_calls", "method", "fields", "note", "started_at", "ended_at"}

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
KEY_RE = re.compile(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+@[A-Za-z0-9._-]+$")
RECEIPT_TIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}([T ].*)?$")
SECRET_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9]{16,}"),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"(?i)\"(api[_-]?key|password|client_secret|access_token)\"\s*:\s*\"[^\"]{4,}\""),
)

FIELD_KEYS = {
    "field_id",
    "class",
    "metric",
    "metric_definition",
    "value",
    "unit",
    "conditions",
    "source",
    "retrieved",
    "verified",
    "verified_method",
    "as_of",
    "confidence",
    "scope",
    "benchmark",
    "benchmark_identity_note",
    "expires",
    "provenance",
}
SOURCE_KEYS = {"url", "revision"}


class StoreError(Exception):
    """Raised when a store cannot be planned against."""


# --------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------


def _is_str(value, min_len=1):
    return isinstance(value, str) and len(value.strip()) >= min_len


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _check_date(errors, where, value):
    if not _is_str(value) or not DATE_RE.match(value):
        errors.append(f"{where}: expected YYYY-MM-DD date, got {value!r}")
        return None
    try:
        return dt.date.fromisoformat(value)
    except ValueError:
        errors.append(f"{where}: impossible calendar date {value!r}")
        return None


def _parse_instant(value):
    """An aware UTC instant, or None for a date-only or unparseable value."""
    if not _is_str(value):
        return None
    text = value.strip()
    if "T" not in text and " " not in text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = dt.datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc)


def _check_timestamp(errors, where, value):
    """Accept a date or an ISO timestamp; reject anything that cannot be read."""
    if not _is_str(value) or not RECEIPT_TIME_RE.match(value.strip()):
        errors.append(f"{where}: expected YYYY-MM-DD or an ISO timestamp, got {value!r}")
        return None
    text = value.strip()
    if "T" in text or " " in text:
        if _parse_instant(text) is None:
            errors.append(f"{where}: not a parseable ISO timestamp: {value!r}")
    else:
        _check_date(errors, where, text)
    return text


def _check_plan_provenance(errors, where, provenance):
    if not isinstance(provenance, dict):
        errors.append(f"{where}: expected an object with {', '.join(sorted(PLAN_PROVENANCE_KEYS))}")
        return
    extra = set(provenance) - PLAN_PROVENANCE_KEYS
    if extra:
        errors.append(f"{where}: unknown keys {sorted(extra)}")
    if "generated_at" in provenance:
        _check_timestamp(errors, f"{where}.generated_at", provenance["generated_at"])
    for key in ("generated_by", "note"):
        if key in provenance and not _is_str(provenance[key]):
            errors.append(f"{where}.{key}: expected a non-empty string")


def route_identity(route):
    """Canonical, comparable route identity: id + revision + settings."""
    return {
        "route_id": route.get("route_id"),
        "revision": route.get("revision"),
        "settings": route.get("settings") or {},
    }


def route_key(route):
    return f"{route.get('route_id')}@{route.get('revision')}"


def _settings_are_scalar(settings, errors, where):
    if not isinstance(settings, dict):
        errors.append(f"{where}.settings: expected an object of scalar settings; got {type(settings).__name__}")
        return
    for key, value in settings.items():
        if not _is_str(key):
            errors.append(f"{where}.settings: keys must be non-empty strings")
        if not isinstance(value, (str, int, float, bool)):
            errors.append(f"{where}.settings[{key!r}]: expected a scalar value")


def _scope_groups_missing(cls, scope):
    missing = []
    for group in REQUIRED_SCOPE.get(cls, ()):
        if not any(key in scope for key in group):
            missing.append(" or ".join(f"scope.{key}" for key in group))
    return missing


# --------------------------------------------------------------------------
# validation
# --------------------------------------------------------------------------


def _check_benchmark(errors, where, benchmark, cls):
    if cls != "quality_benchmark":
        errors.append(f"{where}.benchmark: only quality_benchmark records carry a benchmark identity")
        return
    if not isinstance(benchmark, dict):
        errors.append(f"{where}.benchmark: expected an object with {', '.join(BENCHMARK_KEYS)}")
        return
    for key in BENCHMARK_KEYS:
        if key == "n":
            continue
        if not _is_str(benchmark.get(key)):
            errors.append(f"{where}.benchmark.{key}: required non-empty string (use {UNRECORDED!r} if it is genuinely unknown)")
    n = benchmark.get("n")
    if not _is_int(n) or n < 1:
        errors.append(f"{where}.benchmark.n: expected a positive integer item count")
    extra = set(benchmark) - set(BENCHMARK_KEYS)
    if extra:
        errors.append(f"{where}.benchmark: unknown keys {sorted(extra)}")


def _check_provenance(errors, where, provenance):
    if not isinstance(provenance, list):
        errors.append(f"{where}: expected a list of events")
        return
    for index, event in enumerate(provenance):
        ewhere = f"{where}[{index}]"
        if not isinstance(event, dict):
            errors.append(f"{ewhere}: must be an object")
            continue
        if event.get("event") not in PROVENANCE_EVENTS:
            errors.append(f"{ewhere}.event: expected one of {', '.join(PROVENANCE_EVENTS)}")
        _check_date(errors, f"{ewhere}.date", event.get("date"))
        extra = set(event) - {"event", "date", "note"}
        if extra:
            errors.append(f"{ewhere}: unknown keys {sorted(extra)}")


def _check_field(errors, warnings, where, field_id, field, model, route):
    if not isinstance(field, dict):
        errors.append(f"{where}: field record must be an object")
        return
    unknown = set(field) - FIELD_KEYS
    if unknown:
        errors.append(f"{where}: unknown keys {sorted(unknown)}")
    if field.get("field_id", field_id) != field_id:
        errors.append(f"{where}.field_id: does not match key {field_id!r}")
    cls = field.get("class")
    if cls not in FIELD_CLASSES:
        errors.append(f"{where}.class: expected one of {', '.join(FIELD_CLASSES)}; got {cls!r}")
        return
    if cls in MODEL_LEVEL_ONLY and route is not None:
        errors.append(f"{where}: {cls!r} is a model-level field; quality is collected once per model, not per route")
    if cls in ROUTE_LEVEL_ONLY and route is None:
        errors.append(f"{where}: {cls!r} is a route-level field; store it on the route record it was measured on")
    for key in ("metric", "unit", "conditions"):
        if not _is_str(field.get(key)):
            errors.append(f"{where}.{key}: required non-empty string")
    if not _is_str(field.get("metric_definition"), 8):
        errors.append(f"{where}.metric_definition: required explanation (>=8 chars) of how the value was produced")
    if "value" not in field:
        errors.append(f"{where}.value: required")
    elif not isinstance(field["value"], (int, float, str, bool)):
        errors.append(f"{where}.value: expected scalar number, string, or boolean")
    source = field.get("source")
    if not isinstance(source, dict):
        errors.append(f"{where}.source: required object with url and revision")
    else:
        extra = set(source) - SOURCE_KEYS
        if extra:
            errors.append(f"{where}.source: unknown keys {sorted(extra)}")
        if not _is_str(source.get("url")):
            errors.append(f"{where}.source.url: required")
        elif not re.match(r"^(https?://|local-artifact:|file:)", source["url"]):
            errors.append(f"{where}.source.url: expected http(s) URL, local-artifact:, or file: reference")
        if not _is_str(source.get("revision")):
            errors.append(f"{where}.source.revision: required")
    retrieved = _check_date(errors, f"{where}.retrieved", field.get("retrieved"))
    as_of = _check_date(errors, f"{where}.as_of", field.get("as_of"))
    verified = None
    if "verified" in field:
        verified = _check_date(errors, f"{where}.verified", field["verified"])
        if verified and retrieved and verified < retrieved:
            errors.append(f"{where}.verified: earlier than retrieved; a re-verification cannot precede the first observation")
        if "verified_method" not in field:
            warnings.append(f"{where}.verified_method: absent, so the re-verification cannot be audited")
    elif "verified_method" in field:
        errors.append(f"{where}.verified_method: present without a verified date")
    if retrieved and as_of and as_of > retrieved:
        warnings.append(f"{where}.as_of: later than retrieved; a value cannot be true after it was first observed")
    if field.get("confidence") not in CONFIDENCE:
        errors.append(f"{where}.confidence: expected one of {', '.join(CONFIDENCE)}")

    scope = field.get("scope")
    if not isinstance(scope, dict):
        errors.append(f"{where}.scope: required object declaring model_version, provider, or route")
        scope = {}
    unknown_scope = set(scope) - {"model_version", "provider", "route"}
    if unknown_scope:
        errors.append(f"{where}.scope: unknown keys {sorted(unknown_scope)}")
        return
    not_allowed = set(scope) - ALLOWED_SCOPE[cls]
    if not_allowed:
        errors.append(f"{where}.scope: {cls!r} records may not declare {sorted(not_allowed)}")
    for missing in _scope_groups_missing(cls, scope):
        errors.append(
            f"{where}: {missing} required: without it a change in that identity cannot invalidate the value, "
            "and unknown scope is not compatibility"
        )
    if "model_version" in scope and not _is_str(scope["model_version"]):
        errors.append(f"{where}.scope.model_version: expected a non-empty version string")
    if "provider" in scope and not _is_str(scope["provider"]):
        errors.append(f"{where}.scope.provider: expected a non-empty provider string")
    # A record may preserve an older revision, version or settings value inside
    # its container: that history is what the plan reports as scope_changed. A
    # record that belongs to a different route is a structural error.
    if "route" in scope:
        if route is None:
            errors.append(f"{where}.scope.route: declared on a model-level field; store the record on the route it describes")
        else:
            declared = scope["route"]
            if not isinstance(declared, dict):
                errors.append(f"{where}.scope.route: expected an object with route_id, revision and settings")
            else:
                expected = route_identity(route)
                missing = set(expected) - set(declared)
                extra = set(declared) - set(expected)
                if missing or extra:
                    errors.append(f"{where}.scope.route: expected exactly route_id, revision, settings")
                elif declared.get("route_id") != expected["route_id"]:
                    errors.append(
                        f"{where}.scope.route: belongs to route {declared.get('route_id')!r} but is stored "
                        f"under {expected['route_id']!r}"
                    )
    elif route is not None:
        errors.append(
            f"{where}.scope.route: required on a route-level field; a value measured on one route "
            "cannot be reused for another"
        )

    benchmark = field.get("benchmark")
    if benchmark is None:
        if cls == "quality_benchmark":
            errors.append(
                f"{where}.benchmark: required structured identity "
                f"({', '.join(BENCHMARK_KEYS)}); a quality value without one cannot be "
                "compared or ranked, and migration quarantines the same shape"
            )
    else:
        _check_benchmark(errors, where, benchmark, cls)
    if field.get("benchmark_identity_note") is not None and not _is_str(field.get("benchmark_identity_note"), 8):
        errors.append(f"{where}.benchmark_identity_note: expected a sentence explaining a partial identity")
    if "expires" in field:
        _check_date(errors, f"{where}.expires", field["expires"])
    if "provenance" in field:
        _check_provenance(errors, f"{where}.provenance", field["provenance"])


def _check_policy_spec(errors, where, spec):
    if not isinstance(spec, dict):
        errors.append(f"{where}: expected an object")
        return
    extra = set(spec) - POLICY_KEYS
    if extra:
        errors.append(f"{where}: unknown keys {sorted(extra)}")
    if "max_age_days" in spec:
        value = spec["max_age_days"]
        if not ((_is_int(value) and value >= 0) or value == UNLIMITED):
            errors.append(f"{where}.max_age_days: expected a non-negative integer or {UNLIMITED!r}; got {value!r}")
    if "pinned_ok" in spec and not isinstance(spec["pinned_ok"], bool):
        errors.append(f"{where}.pinned_ok: expected boolean")


def _check_conflicts(errors, warnings, where, conflicts, fields, model, route):
    if not isinstance(conflicts, list):
        errors.append(f"{where}.conflicts: expected a list")
        return
    for index, conflict in enumerate(conflicts):
        cwhere = f"{where}.conflicts[{index}]"
        if not isinstance(conflict, dict):
            errors.append(f"{cwhere}: must be an object")
            continue
        if conflict.get("field") not in fields:
            errors.append(f"{cwhere}.field: must name a field present at this level")
        records = conflict.get("records")
        if not isinstance(records, list) or len(records) < 2:
            errors.append(f"{cwhere}.records: need at least two competing records")
            continue
        for rindex, record in enumerate(records):
            if not isinstance(record, dict) or "value" not in record:
                errors.append(f"{cwhere}.records[{rindex}].value: required")


def validate_store(store):
    """Return (errors, warnings) for a parsed store object."""
    errors, warnings = [], []
    if not isinstance(store, dict):
        return ["root: store must be a JSON object"], []

    schema = store.get("schema")
    if schema == SCHEMA_STORE_V1:
        return [
            "root.schema: role-model-evidence-store/v1 is not planned directly; run "
            "`evidence_store.py migrate <store> --out <new> --at YYYY-MM-DD` and use the v2 output"
        ], []
    if schema != SCHEMA_STORE:
        errors.append(f"root.schema: expected {SCHEMA_STORE!r}, got {schema!r}")
    if store.get("example_only") is True:
        warnings.append("store is marked example_only=true (fictional data): never use it for a real decision")

    models = store.get("models")
    if not isinstance(models, list) or not models:
        errors.append("root.models: required non-empty list")
        models = []

    seen_keys = set()
    known_route_keys = {}
    for index, model in enumerate(models):
        where = f"models[{index}]"
        if not isinstance(model, dict):
            errors.append(f"{where}: must be an object")
            continue
        for key in ("model_key", "provider", "model_id", "version"):
            if not _is_str(model.get(key)):
                errors.append(f"{where}.{key}: required non-empty string")
        model_key = model.get("model_key")
        if _is_str(model_key):
            if not KEY_RE.match(model_key):
                errors.append(f"{where}.model_key: expected provider/model@version form, got {model_key!r}")
            if model_key in seen_keys:
                errors.append(f"{where}.model_key: duplicate model identity {model_key!r}")
            seen_keys.add(model_key)
            version = model.get("version")
            if _is_str(version) and not model_key.endswith("@" + version):
                warnings.append(f"{where}.model_key: should end with @{version} to bind the record to a revision")

        routes = model.get("routes", [])
        if not isinstance(routes, list):
            errors.append(f"{where}.routes: expected a list")
            routes = []
        route_ids = {}
        for rindex, route in enumerate(routes):
            rwhere = f"{where}.routes[{rindex}]"
            if not isinstance(route, dict):
                errors.append(f"{rwhere}: must be an object")
                continue
            for key in ("route_id", "revision"):
                if not _is_str(route.get(key)):
                    errors.append(f"{rwhere}.{key}: required non-empty string")
            if "settings" not in route:
                errors.append(f"{rwhere}.settings: required object (may be empty) so route identity is explicit")
            else:
                _settings_are_scalar(route["settings"], errors, rwhere)
            if _is_str(route.get("route_id")) and _is_str(route.get("revision")):
                key = route_key(route)
                identity = route_identity(route)
                if key in route_ids and route_ids[key] != identity:
                    errors.append(
                        f"{rwhere}: duplicate route identity {key!r} with different settings; "
                        "two routes with the same id and revision must share one settings object"
                    )
                route_ids[key] = identity
            fields = route.get("fields")
            if not isinstance(fields, dict):
                errors.append(f"{rwhere}.fields: required object keyed by field id (may be empty)")
                fields = {}
            elif not fields:
                warnings.append(f"{rwhere}.fields: route has no evidence yet; every required field will be planned")
            for field_id, field in fields.items():
                _check_field(errors, warnings, f"{rwhere}.fields[{field_id!r}]", field_id, field, model, route)
            _check_conflicts(errors, warnings, rwhere, route.get("conflicts", []), fields, model, route)
        if _is_str(model_key):
            known_route_keys[model_key] = set(route_ids)

        fields = model.get("fields")
        if not isinstance(fields, dict):
            errors.append(f"{where}.fields: required object keyed by field id (may be empty)")
            fields = {}
        elif not fields:
            warnings.append(f"{where}.fields: model has no model-level evidence yet")
        for field_id, field in fields.items():
            _check_field(errors, warnings, f"{where}.fields[{field_id!r}]", field_id, field, model, None)
        _check_conflicts(errors, warnings, where, model.get("conflicts", []), fields, model, None)

    roles = store.get("roles", [])
    if roles is None:
        roles = []
    if not isinstance(roles, list):
        errors.append("root.roles: expected a list")
        roles = []
    role_ids = set()
    for index, role in enumerate(roles):
        where = f"roles[{index}]"
        if not isinstance(role, dict):
            errors.append(f"{where}: must be an object")
            continue
        if not _is_str(role.get("role_id")):
            errors.append(f"{where}.role_id: required")
            continue
        if role["role_id"] in role_ids:
            errors.append(f"{where}.role_id: duplicate {role['role_id']!r}")
        role_ids.add(role["role_id"])
        required = role.get("required_fields")
        if not isinstance(required, list) or not required or any(not _is_str(f) for f in required):
            errors.append(f"{where}.required_fields: required non-empty list of field ids")
        candidates = role.get("candidate_models", [])
        if not isinstance(candidates, list):
            errors.append(f"{where}.candidate_models: expected a list")
            candidates = []
        for candidate in candidates:
            if candidate not in seen_keys:
                errors.append(f"{where}.candidate_models: unknown model_key {candidate!r}")
        routes_choice = role.get("routes", {})
        if not isinstance(routes_choice, dict):
            errors.append(f"{where}.routes: expected an object of model_key -> [route_id@revision]")
            routes_choice = {}
        for model_key, keys in routes_choice.items():
            if model_key not in seen_keys:
                errors.append(f"{where}.routes: unknown model_key {model_key!r}")
                continue
            if not isinstance(keys, list) or any(not _is_str(key) for key in keys):
                errors.append(f"{where}.routes[{model_key!r}]: expected a list of route_id@revision strings")
                continue
            for key in keys:
                if key not in known_route_keys.get(model_key, set()):
                    errors.append(f"{where}.routes[{model_key!r}]: unknown route {key!r}")

    policy = store.get("freshness_policy")
    if policy is not None:
        if not isinstance(policy, dict):
            errors.append("root.freshness_policy: expected an object")
        else:
            for cls, spec in policy.items():
                if cls not in FIELD_CLASSES:
                    errors.append(f"root.freshness_policy: unknown field class {cls!r}")
                else:
                    _check_policy_spec(errors, f"root.freshness_policy[{cls!r}]", spec)

    quarantine = store.get("quarantine", [])
    if not isinstance(quarantine, list):
        errors.append("root.quarantine: expected a list")
    else:
        for index, item in enumerate(quarantine):
            where = f"quarantine[{index}]"
            if not isinstance(item, dict):
                errors.append(f"{where}: must be an object")
                continue
            if not _is_str(item.get("id")) or not _is_str(item.get("reason")):
                errors.append(f"{where}: id and reason are required")
            if not isinstance(item.get("record"), dict):
                errors.append(f"{where}.record: expected the preserved record object")
        if quarantine:
            warnings.append(f"quarantine: {len(quarantine)} record(s) are preserved but unusable until re-scoped or refreshed")

    migrations = store.get("migrations", [])
    if not isinstance(migrations, list):
        errors.append("root.migrations: expected a list")
    else:
        for index, item in enumerate(migrations):
            where = f"migrations[{index}]"
            if not isinstance(item, dict):
                errors.append(f"{where}: must be an object")
                continue
            if item.get("from") != SCHEMA_STORE_V1 or item.get("to") != SCHEMA_STORE:
                errors.append(f"{where}: expected from={SCHEMA_STORE_V1!r} to={SCHEMA_STORE!r}")
            _check_date(errors, f"{where}.at", item.get("at"))

    text = json.dumps(store, ensure_ascii=False)
    for pattern in SECRET_PATTERNS:
        if pattern.search(text):
            errors.append("root: store looks like it contains a credential or private key; strip secrets before saving")

    return errors, warnings


# --------------------------------------------------------------------------
# planning
# --------------------------------------------------------------------------


def _policy(store, override):
    policy = {cls: dict(spec) for cls, spec in DEFAULT_POLICY.items()}
    for layer in (store.get("freshness_policy") or {}, override or {}):
        if not isinstance(layer, dict):
            raise StoreError("freshness policy must be an object of class -> settings")
        for cls, spec in layer.items():
            if cls not in policy:
                raise StoreError(f"unknown freshness class {cls!r}; expected one of {', '.join(FIELD_CLASSES)}")
            if not isinstance(spec, dict):
                raise StoreError(f"freshness policy for {cls!r} must be an object")
            unknown = set(spec) - POLICY_KEYS
            if unknown:
                raise StoreError(f"freshness policy for {cls!r} has unknown keys {sorted(unknown)}")
            if "max_age_days" in spec:
                max_age = spec["max_age_days"]
                if not ((_is_int(max_age) and max_age >= 0) or max_age == UNLIMITED):
                    raise StoreError(
                        f"freshness policy for {cls!r}: max_age_days must be a non-negative integer day count "
                        f"or {UNLIMITED!r}; got {max_age!r}"
                    )
            if "pinned_ok" in spec and not isinstance(spec["pinned_ok"], bool):
                raise StoreError(f"freshness policy for {cls!r}: pinned_ok must be boolean; got {spec['pinned_ok']!r}")
            policy[cls].update(spec)
    return policy


def _date(value, where):
    try:
        return dt.date.fromisoformat(value)
    except (TypeError, ValueError):
        raise StoreError(f"{where}: expected YYYY-MM-DD date, got {value!r}") from None


def _field_class(field_id):
    prefix = field_id.split(".")[0]
    return prefix if prefix in FIELD_CLASSES else None


def _benchmark_identity(field):
    benchmark = (field or {}).get("benchmark")
    if not isinstance(benchmark, dict):
        return None
    return {key: benchmark[key] for key in BENCHMARK_KEYS if key in benchmark}


def _last_checked(field):
    """The latest date on which the value was checked against its source."""
    dates = [field.get("retrieved")]
    if field.get("verified"):
        dates.append(field["verified"])
    dates = [value for value in dates if _is_str(value)]
    return max(dates) if dates else None


def _entry_id(model_key, route, field_id):
    return f"{model_key}|{route_key(route) if route else '-'}|{field_id}"


def _decorate(base, field, roles, model_key, route):
    entry = {
        "entry_id": _entry_id(model_key, route, base["field"]),
        "model_key": model_key,
        "route": route_key(route) if route else None,
        "field": base["field"],
        "roles": sorted(set(roles)),
        "class": field.get("class") if field else _field_class(base["field"]),
        "confidence": field.get("confidence") if field else None,
        "as_of": field.get("as_of") if field else None,
        "verified": field.get("verified") if field else None,
        "last_checked": _last_checked(field) if field else None,
        "scope": field.get("scope") if field else None,
    }
    if field and "value" in field:
        entry["value"] = field["value"]
        entry["unit"] = field.get("unit")
    identity = _benchmark_identity(field)
    if identity:
        entry["benchmark"] = identity
    entry.update(base)
    return entry


def _identity_complete(entry):
    """True when this entry records a value for every benchmark identity component.

    An absent ``benchmark``, an empty one, a missing component or the
    ``unrecorded`` sentinel all leave the identity unknown. An unknown identity
    can be neither a match nor a definite difference.
    """
    benchmark = entry.get("benchmark")
    if not isinstance(benchmark, dict) or not benchmark:
        return False
    return all(
        key in benchmark and benchmark[key] is not None and str(benchmark[key]) != UNRECORDED
        for key in BENCHMARK_KEYS
    )


def _comparability(entries):
    """Cross-model comparability of reused benchmark fields.

    Comparability requires the same structured identity AND the same unit. A
    component marked 'unrecorded' is unknown, never a match: two unrecorded
    components do not make two values comparable.
    """
    grouped = {}
    for entry in entries:
        if entry.get("class") != "quality_benchmark":
            continue
        # A missing value has no identity to compare; the refresh bucket already
        # reports it. A present value with no structured identity is not a
        # silent skip: it is an unknown identity, so it stays visible and can
        # never be rank-eligible.
        if entry.get("value") is None:
            continue
        grouped.setdefault(entry["field"], []).append(entry)

    result = {}
    for field_id, items in sorted(grouped.items()):
        models = {entry["model_key"] for entry in items}
        if len(models) < 2:
            continue
        identities = {tuple(sorted((entry.get("benchmark") or {}).items())) for entry in items}
        incomplete = any(not _identity_complete(entry) for entry in items)
        units = {entry.get("unit") for entry in items}
        differences = []
        # An identity that is unknown on either side supports no difference
        # claim: only compare component values when both sides recorded them.
        if not incomplete and len(identities) > 1:
            known = [entry.get("benchmark") or {} for entry in items]
            for key in BENCHMARK_KEYS:
                if len({str(identity.get(key)) for identity in known}) > 1:
                    differences.append(key)
        if len(units) > 1:
            differences.append("unit")
        if len(units) > 1:
            status = "mismatch"
        elif incomplete:
            status = "unknown"
        elif len(identities) > 1:
            status = "mismatch"
        else:
            status = "ok"
        grouped_identities = {}
        for entry in items:
            key = tuple(sorted((entry.get("benchmark") or {}).items()))
            grouped_identities.setdefault(key, set()).add(entry["model_key"])
        groups = [
            {"identity": dict(identity), "models": sorted(models), "n": len(models)}
            for identity, models in sorted(
                grouped_identities.items(), key=lambda item: json.dumps(dict(item[0]), sort_keys=True)
            )
        ]
        report = {
            "status": status,
            "models": len(models),
            "identities": [dict(identity) for identity in sorted(identities)],
            "groups": groups,
            "rank_eligible": status == "ok",
        }
        if differences:
            report["differences"] = sorted(set(differences))
        result[field_id] = report
    return result


def _model_locations(model):
    """Map field_id -> list of routes (None for model level) where it is recorded."""
    locations = {}
    for field_id in model.get("fields", {}):
        locations.setdefault(field_id, []).append(None)
    for route in model.get("routes", []):
        for field_id in route.get("fields", {}):
            locations.setdefault(field_id, []).append(route)
    return locations


def _selected_routes(role, model):
    declared = (role.get("routes") or {}).get(model["model_key"])
    routes = model.get("routes", [])
    if declared:
        by_key = {route_key(route): route for route in routes}
        missing = [key for key in declared if key not in by_key]
        if missing:
            raise StoreError(f"role {role['role_id']!r} names unknown route(s) {missing} for {model['model_key']}")
        return [by_key[key] for key in declared]
    if len(routes) == 1:
        return [routes[0]]
    if not routes:
        return []
    return None  # ambiguous: several routes and the role did not choose


def _targets(role, model):
    """Yield (route_or_None, field_id, forced_reason) for one role and model.

    Route-level evidence wins over a model-level record of the same field when
    the role chose a route: a provider list price and a route tier price are
    different facts, and citing both would double-list one requirement.
    """
    locations = _model_locations(model)
    selected = _selected_routes(role, model)
    for field_id in role.get("required_fields", []):
        found = locations.get(field_id) or []
        model_level = None in found
        route_levels = [route for route in found if route is not None]

        if route_levels:
            if selected is None:
                yield None, field_id, "route_selection_required"
                continue
            chosen = [route for route in route_levels if route in selected]
            if chosen:
                for route in chosen:
                    yield route, field_id, None
                continue
            if selected:
                # Recorded on other routes only: the chosen route has a gap.
                for route in selected:
                    yield route, field_id, None
                continue

        if model_level:
            yield None, field_id, None
            continue

        cls = _field_class(field_id)
        # A missing price or latency belongs to a route tier; a missing
        # capability, privacy or refusal fact is a model/provider fact.
        route_capable = cls in ("price", "latency")
        if route_capable and model.get("routes"):
            if selected is None:
                yield None, field_id, "route_selection_required"
            else:
                for route in selected:
                    yield route, field_id, None
        else:
            yield None, field_id, None


def build_plan(store, as_of, roles=None, offline=False, policy_override=None, provenance=None):
    """Build a deterministic reuse/refresh/hold plan. Raises StoreError on bad input.

    ``provenance`` is optional and caller-supplied: a plan never reads the wall
    clock on its own. Pass ``generated_at`` when the plan is written, so a later
    ledger entry can show whether collection started after the plan.
    """
    errors, warnings = validate_store(store)
    if errors:
        raise StoreError("invalid store:\n  " + "\n  ".join(errors))
    if provenance is not None:
        provenance_errors = []
        _check_plan_provenance(provenance_errors, "provenance", provenance)
        if provenance_errors:
            raise StoreError("invalid plan provenance:\n  " + "\n  ".join(provenance_errors))

    policy = _policy(store, policy_override)
    as_of_date = _date(as_of, "--as-of")

    defined_roles = store.get("roles") or []
    known = {role["role_id"] for role in defined_roles}
    if roles:
        unknown = [role for role in roles if role not in known]
        if unknown:
            raise StoreError(f"unknown role id(s) {unknown}; store defines {sorted(known)}")
        selected_roles = [role for role in defined_roles if role["role_id"] in roles]
    else:
        selected_roles = defined_roles

    model_by_key = {model["model_key"]: model for model in store["models"]}

    targets = {}
    for role in selected_roles:
        candidates = role.get("candidate_models") or list(model_by_key)
        for model_key in candidates:
            if model_key not in model_by_key:
                raise StoreError(f"role {role['role_id']!r} references unknown model {model_key!r}")
            model = model_by_key[model_key]
            for route, field_id, forced_reason in _targets(role, model):
                key = (model_key, route_key(route) if route else None, field_id)
                record = targets.setdefault(key, {"roles": set(), "forced": None, "route": route})
                record["roles"].add(role["role_id"])
                if forced_reason:
                    record["forced"] = forced_reason

    reuse, refresh, hold, conflicts = [], [], [], []
    for (model_key, rkey, field_id) in sorted(targets, key=lambda item: (item[0], item[1] or "", item[2])):
        record = targets[(model_key, rkey, field_id)]
        model = model_by_key[model_key]
        route = record["route"]
        role_ids = record["roles"]
        fields = route["fields"] if route is not None else model["fields"]
        conflict = next(
            (
                conflict
                for conflict in (route.get("conflicts", []) if route is not None else model.get("conflicts", []))
                if conflict.get("field") == field_id
            ),
            None,
        )
        base = {"field": field_id}

        if record["forced"] == "route_selection_required":
            hold.append(
                _decorate(
                    dict(base, reason="route_selection_required", detail="several routes serve this model; choose one in the role card"),
                    None,
                    role_ids,
                    model_key,
                    None,
                )
            )
            continue

        if field_id not in fields:
            entry = _decorate(
                dict(base, reason="missing_offline" if offline else "missing_required_evidence"),
                None,
                role_ids,
                model_key,
                route,
            )
            (hold if offline else refresh).append(entry)
            continue

        field = fields[field_id]
        entry = _decorate(base, field, role_ids, model_key, route)

        if conflict:
            conflicts.append(
                dict(
                    entry,
                    reason="unresolved_conflict",
                    records=[
                        {"value": item.get("value"), "source": item.get("source"), "as_of": item.get("as_of")}
                        for item in conflict.get("records", [])
                    ],
                )
            )
            decision = dict(entry, reason="conflict_offline" if offline else "unresolved_conflict")
            (hold if offline else refresh).append(decision)
            continue

        current = {"model_version": model.get("version"), "provider": model.get("provider")}
        if route is not None:
            current["route"] = route_identity(route)
        recorded_scope = field.get("scope", {}) or {}
        changed = [
            (key, recorded_scope[key], current[key])
            for key in sorted(recorded_scope)
            if key in current and recorded_scope[key] != current[key]
        ]
        if changed:
            key, recorded, now = changed[0]
            decision = dict(entry, reason="scope_changed", scope_key=key, recorded=recorded, current=now)
            if key == "route" and isinstance(recorded, dict) and isinstance(now, dict):
                decision["route_changed"] = sorted(name for name in recorded if recorded.get(name) != now.get(name))
            (hold if offline else refresh).append(decision)
            continue

        if field.get("expires"):
            expiry = _date(field["expires"], f"{model_key}.{field_id}.expires")
            if as_of_date > expiry:
                decision = dict(entry, reason="expired", expires=field["expires"])
                (hold if offline else refresh).append(decision)
                continue

        future = [
            name
            for name in ("as_of", "retrieved", "verified")
            if field.get(name) and _date(field[name], f"{model_key}.{field_id}.{name}") > as_of_date
        ]
        if future:
            decision = dict(entry, reason="future_dated", future_field=future[0])
            (hold if offline else refresh).append(decision)
            continue

        checked = _date(_last_checked(field), f"{model_key}.{field_id}.verified")
        age = (as_of_date - checked).days
        spec = policy[field["class"]]
        pinned = spec.get("pinned_ok") and recorded_scope.get("model_version") == current["model_version"]
        if pinned:
            reuse.append(dict(entry, reason="pinned_revision", age_days=age))
        elif spec["max_age_days"] == UNLIMITED:
            reuse.append(dict(entry, reason="policy_unlimited", age_days=age))
        elif age <= spec["max_age_days"]:
            reverified = bool(field.get("verified")) and field["verified"] > field["retrieved"]
            reuse.append(dict(entry, reason="reverified" if reverified else "fresh", age_days=age, max_age_days=spec["max_age_days"]))
        else:
            decision = dict(
                entry,
                reason="stale_offline" if offline else "stale",
                age_days=age,
                max_age_days=spec["max_age_days"],
            )
            (hold if offline else refresh).append(decision)

    shared = sum(1 for entry in reuse + refresh + hold if len(entry.get("roles", [])) > 1)
    low_confidence = sum(1 for entry in reuse if entry.get("confidence") == "low")
    comparability = _comparability(reuse + refresh + hold)
    incomparable = sorted(field_id for field_id, report in comparability.items() if report["status"] != "ok")
    for field_id in incomparable:
        warnings.append(
            f"comparability: {field_id} is {comparability[field_id]['status']} across models; "
            "values recorded under different or unrecorded benchmark identities must not be ranked against each other"
        )

    return {
        "schema": SCHEMA_PLAN,
        "store_id": store.get("store_id"),
        "store_schema": store.get("schema"),
        "as_of": as_of,
        "offline": bool(offline),
        "provenance": copy.deepcopy(provenance) if provenance is not None else None,
        "planned_network_needed": bool(refresh),
        "collection_observed": False,
        "roles": sorted({role for entry in reuse + refresh + hold + conflicts for role in entry.get("roles", [])}),
        "reuse": reuse,
        "refresh": refresh,
        "hold": hold,
        "conflicts": conflicts,
        "comparability": comparability,
        "summary": {
            "targets": len(targets),
            "reuse": len(reuse),
            "refresh": len(refresh),
            "hold": len(hold),
            "conflicts": len(conflicts),
            "shared_across_roles": shared,
            "low_confidence_reused": low_confidence,
            "quarantined": len(store.get("quarantine", []) or []),
        },
        "warnings": warnings,
    }


# --------------------------------------------------------------------------
# collection receipt and ledger
# --------------------------------------------------------------------------


def validate_receipt(receipt):
    """Return a list of errors for a collection receipt object."""
    errors = []
    if not isinstance(receipt, dict):
        return ["receipt: expected an object"]
    if receipt.get("schema") != SCHEMA_RECEIPT:
        errors.append(f"receipt.schema: expected {SCHEMA_RECEIPT!r}")
    observed = _check_timestamp(errors, "receipt.observed_at", receipt.get("observed_at"))
    calls = receipt.get("network_calls")
    if not _is_int(calls) or calls < 0:
        errors.append(f"receipt.network_calls: expected a non-negative integer; got {calls!r}")
    if not _is_str(receipt.get("method")):
        errors.append("receipt.method: required description of how collection happened")
    fields = receipt.get("fields")
    if not isinstance(fields, list) or any(not _is_str(item) for item in fields):
        errors.append("receipt.fields: expected a list of plan entry ids")
        fields = []
    if _is_int(calls) and calls == 0 and fields:
        errors.append("receipt.network_calls: zero calls cannot have collected fields; record the calls or clear the field list")
    started = ended = None
    if "started_at" in receipt:
        started = _check_timestamp(errors, "receipt.started_at", receipt["started_at"])
    if "ended_at" in receipt:
        ended = _check_timestamp(errors, "receipt.ended_at", receipt["ended_at"])
    if started and observed:
        _check_order(errors, "receipt.started_at", started, "receipt.observed_at", observed)
    if observed and ended:
        _check_order(errors, "receipt.observed_at", observed, "receipt.ended_at", ended)
    if started and ended:
        _check_order(errors, "receipt.started_at", started, "receipt.ended_at", ended)
    extra = set(receipt) - RECEIPT_KEYS
    if extra:
        errors.append(f"receipt: unknown keys {sorted(extra)}")
    return errors


def _check_order(errors, early_where, early, late_where, late):
    early_at = _parse_instant(early)
    late_at = _parse_instant(late)
    if early_at is not None and late_at is not None:
        if early_at > late_at:
            errors.append(f"{early_where}: later than {late_where}")
        return
    try:
        early_day = dt.date.fromisoformat(early[:10])
        late_day = dt.date.fromisoformat(late[:10])
    except (TypeError, ValueError):
        return
    if early_day > late_day:
        errors.append(f"{early_where}: later than {late_where}")


def _collection_chronology(provenance, receipt):
    """Compare the persisted plan time with the observed collection window.

    The start matters: a receipt that records only its end time cannot show
    that collection began after the plan.
    """
    if receipt is None:
        return "not_observed", "no_receipt"
    generated = (provenance or {}).get("generated_at") if isinstance(provenance, dict) else None
    if not generated:
        return "unknown", "no_plan_provenance"
    plan_at = _parse_instant(generated)
    if plan_at is None:
        return "unknown", "unknown_plan_time"
    start_value = receipt.get("started_at")
    end_value = receipt.get("ended_at") or receipt.get("observed_at")
    end_at = _parse_instant(end_value)
    if end_at is None:
        return "unknown", "unknown_collection_time"
    if end_at < plan_at:
        return "collection_before_plan", "ended_before_plan"
    if start_value is None:
        return "unknown", "collection_start_not_recorded"
    start_at = _parse_instant(start_value)
    if start_at is None:
        return "unknown", "unknown_collection_time"
    if start_at < plan_at:
        return "collection_straddles_plan", "started_before_plan"
    return "plan_first", "started_at"


_CHRONOLOGY_WARNINGS = {
    "no_plan_provenance": (
        "plan_provenance_missing",
        "the plan carries no generated_at, so plan-first cannot be shown",
    ),
    "unknown_plan_time": (
        "plan_provenance_missing",
        "the plan generation time has no readable instant, so ordering within that day is unknown",
    ),
    "collection_start_not_recorded": (
        "collection_start_not_recorded",
        "only the end of collection is attested; a start before the plan cannot be ruled out",
    ),
    "unknown_collection_time": (
        "chronology_unknown",
        "the receipt time has no readable instant, so the order is unknown",
    ),
}


LEDGER_PLAN_KEYS = ("as_of", "offline", "planned_network_needed", "refresh", "roles", "summary")
LEDGER_PLAN_COUNTS = ("reuse", "refresh", "hold", "conflicts")


def _check_plan_shape(errors, plan):
    """Validate the plan fields the ledger records, so a bad file is a StoreError.

    A plan is untrusted input: it may be a store, a list, or a hand-edited file.
    Every field read by ``ledger_entry`` is checked here, so a malformed plan
    fails once with a readable message instead of a KeyError part-way through.
    """
    if not isinstance(plan, dict):
        errors.append(f"plan: expected a JSON object; got {type(plan).__name__}")
        return
    if plan.get("schema") != SCHEMA_PLAN:
        errors.append(f"plan.schema: expected {SCHEMA_PLAN!r}; got {plan.get('schema')!r}")
    for key in LEDGER_PLAN_KEYS:
        if key not in plan:
            errors.append(f"plan.{key}: required key is missing")
    if "as_of" in plan and not _is_str(plan["as_of"]):
        errors.append(f"plan.as_of: expected a non-empty string; got {plan['as_of']!r}")
    for key in ("offline", "planned_network_needed"):
        if key in plan and not isinstance(plan[key], bool):
            errors.append(f"plan.{key}: expected a boolean; got {plan[key]!r}")
    if "refresh" in plan:
        refresh = plan["refresh"]
        if not isinstance(refresh, list):
            errors.append(f"plan.refresh: expected a list of entries; got {type(refresh).__name__}")
        elif any(not isinstance(item, dict) or not _is_str(item.get("entry_id")) for item in refresh):
            errors.append("plan.refresh: every entry must be an object with a non-empty entry_id")
    if "roles" in plan:
        roles = plan["roles"]
        if not isinstance(roles, list) or any(not _is_str(role) for role in roles):
            errors.append("plan.roles: expected a list of role id strings")
    if "summary" in plan:
        summary = plan["summary"]
        if not isinstance(summary, dict):
            errors.append(f"plan.summary: expected an object of counts; got {type(summary).__name__}")
        else:
            for key in LEDGER_PLAN_COUNTS:
                value = summary.get(key)
                if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                    errors.append(f"plan.summary.{key}: expected a non-negative integer; got {value!r}")


def ledger_entry(plan, run_id, note="", receipt=None, provenance=None):
    """One append-only line describing what a run planned and what it observed."""
    shape_errors = []
    _check_plan_shape(shape_errors, plan)
    if shape_errors:
        raise StoreError("invalid plan:\n  " + "\n  ".join(shape_errors))
    summary = plan["summary"]
    if receipt is not None:
        errors = validate_receipt(receipt)
        if errors:
            raise StoreError("invalid collection receipt:\n  " + "\n  ".join(errors))
    persisted = provenance if provenance is not None else plan.get("provenance")
    if persisted is not None:
        errors = []
        _check_plan_provenance(errors, "plan provenance", persisted)
        if errors:
            raise StoreError("invalid plan provenance:\n  " + "\n  ".join(errors))
    planned_ids = {entry["entry_id"] for entry in plan.get("refresh", [])}
    receipt_fields = list((receipt or {}).get("fields", []))
    extra = sorted(set(receipt_fields) - planned_ids)
    chronology, basis = _collection_chronology(persisted, receipt)

    violations, warnings = [], []
    if receipt is None:
        warnings.append(
            {
                "code": "collection_not_observed",
                "detail": "no receipt was supplied; the plan does not show whether any request was made",
            }
        )
    else:
        if receipt["network_calls"] > 0 and not plan["planned_network_needed"]:
            violations.append(
                {
                    "code": "unplanned_collection",
                    "detail": f"{receipt['network_calls']} call(s) while the plan required none",
                }
            )
        if extra:
            violations.append(
                {
                    "code": "receipt_fields_outside_plan",
                    "fields": extra,
                    "detail": "the receipt collected entries that are not in the plan refresh list",
                }
            )
        if chronology == "collection_before_plan":
            violations.append(
                {"code": "collection_before_plan", "detail": "collection ended before the plan was written"}
            )
        elif chronology == "collection_straddles_plan":
            violations.append(
                {"code": "collection_straddles_plan", "detail": "collection started before the plan was written"}
            )
        elif chronology == "unknown":
            warning = _CHRONOLOGY_WARNINGS.get(basis)
            if warning:
                warnings.append({"code": warning[0], "detail": warning[1]})

    if receipt is None:
        compliance = "unknown"
    elif violations:
        compliance = "violated"
    elif chronology == "plan_first":
        compliance = "met"
    else:
        compliance = "unknown"

    return {
        "run": run_id,
        "plan_schema": plan.get("schema"),
        "store_id": plan.get("store_id"),
        "store_schema": plan.get("store_schema"),
        "as_of": plan["as_of"],
        "offline": plan["offline"],
        "plan_provenance": copy.deepcopy(persisted) if persisted is not None else None,
        "planned_network_needed": plan["planned_network_needed"],
        "collection_observed": receipt is not None,
        "collection_receipt": receipt,
        "collection_started_at": receipt.get("started_at") if receipt else None,
        "collection_ended_at": (receipt.get("ended_at") or receipt.get("observed_at")) if receipt else None,
        "plan_chronology": chronology,
        "chronology_basis": basis,
        "unplanned_collection": bool(receipt and not plan["planned_network_needed"] and receipt["network_calls"] > 0),
        "unplanned_fields": extra,
        "unplanned_fields_outside_plan": bool(extra),
        "violations": violations,
        "warnings": warnings,
        "plan_compliance": compliance,
        "roles": plan["roles"],
        "reuse": summary["reuse"],
        "refresh": summary["refresh"],
        "hold": summary["hold"],
        "conflicts": summary["conflicts"],
        "note": note,
    }


def append_ledger(path, entry):
    """Append entry to a JSONL ledger; refuse a duplicate run id.

    The entry is serialized before the file is opened, so a bad entry cannot
    create or truncate the ledger. IO failures surface as StoreError.
    """
    path = Path(path)
    existing = set()
    if path.exists():
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise StoreError(f"{path}: cannot read the existing ledger: {exc}") from None
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                raise StoreError(f"{path}: existing ledger line is not valid JSON") from None
            if not isinstance(record, dict):
                raise StoreError(f"{path}: existing ledger line is not a JSON object")
            existing.add(record.get("run"))
    if entry["run"] in existing:
        raise StoreError(f"ledger already has a run named {entry['run']!r}; choose a new run id")
    line = json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n"
    try:
        with path.open("a", encoding="utf-8") as handle:
            handle.write(line)
    except OSError as exc:
        raise StoreError(f"{path}: cannot append the ledger entry: {exc.strerror or exc}") from None


# --------------------------------------------------------------------------
# migration
# --------------------------------------------------------------------------

MIGRATION_NOTE_SETTINGS = "v1 route settings were free text; preserved verbatim as settings.legacy_descriptor"
MIGRATION_NOTE_BENCHMARK = (
    "v1 benchmark identity had no split, settings or denominator; marked 'unrecorded' so values stay unranked "
    "until the identity is refreshed"
)


def _migration_problem(cls, scope):
    if cls not in FIELD_CLASSES:
        return f"unknown field class {cls!r}"
    not_allowed = set(scope) - ALLOWED_SCOPE[cls]
    if not_allowed:
        return f"scope keys {sorted(not_allowed)} are not valid for class {cls!r}"
    missing = _scope_groups_missing(cls, scope)
    if missing:
        return "missing " + " and ".join(missing)
    return None


def migrate_store(store, at):
    """Convert a v1 store into a v2 store without reinterpreting any value.

    Records whose scope cannot be bound are moved to ``quarantine`` with the
    original record intact, never guessed into a route or provider.
    """
    if not isinstance(store, dict) or store.get("schema") != SCHEMA_STORE_V1:
        raise StoreError(f"migrate expects a {SCHEMA_STORE_V1!r} store")
    _date(at, "--at")

    out = {
        "schema": SCHEMA_STORE,
        "store_id": store.get("store_id"),
        "example_only": store.get("example_only", False),
        "note": store.get("note", ""),
        "models": [],
        "roles": copy.deepcopy(store.get("roles", []) or []),
        "quarantine": [],
        "migrations": [],
    }
    if "freshness_policy" in store:
        out["freshness_policy"] = copy.deepcopy(store["freshness_policy"])

    quarantined = 0
    moved = 0
    notes = []
    settings_note_used = False
    benchmark_note_used = False

    for model in store.get("models", []) or []:
        if not isinstance(model, dict):
            raise StoreError("migrate: every model must be an object")
        route_v1 = model.get("route")
        routes_out = []
        if route_v1:
            settings = route_v1.get("settings")
            if isinstance(settings, dict):
                canonical = copy.deepcopy(settings)
            elif _is_str(settings):
                canonical = {"legacy_descriptor": settings}
                settings_note_used = True
            else:
                canonical = {}
            routes_out.append(
                {
                    "route_id": route_v1.get("route_id"),
                    "revision": route_v1.get("revision"),
                    "settings": canonical,
                    "fields": {},
                    "conflicts": [],
                }
            )
        model_out = {
            "model_key": model.get("model_key"),
            "provider": model.get("provider"),
            "model_id": model.get("model_id"),
            "version": model.get("version"),
            "fields": {},
            "routes": routes_out,
            "conflicts": [],
        }
        destination = {}

        for field_id, original in (model.get("fields") or {}).items():
            where = f"models[{model.get('model_key')!r}].fields[{field_id!r}]"
            record = copy.deepcopy(original)
            record.pop("invalidated_by", None)
            scope = record.get("scope") or {}
            if not isinstance(scope, dict):
                out["quarantine"].append({"id": where, "reason": "scope is not an object", "record": copy.deepcopy(original)})
                quarantined += 1
                continue
            scope.pop("invalidated_by", None)
            cls = record.get("class")

            route_revision = scope.pop("route_revision", None)
            route_field = False
            if "route" in scope:
                out["quarantine"].append({"id": where, "reason": "v1 record already carries a v2 route scope", "record": copy.deepcopy(original)})
                quarantined += 1
                continue
            if route_revision is not None:
                if not route_v1:
                    out["quarantine"].append({"id": where, "reason": "record is scoped to a route revision but the model has no route", "record": copy.deepcopy(original)})
                    quarantined += 1
                    continue
                if route_revision != route_v1.get("revision"):
                    out["quarantine"].append(
                        {"id": where, "reason": f"record is scoped to route revision {route_revision!r} but the model route is {route_v1.get('revision')!r}", "record": copy.deepcopy(original)}
                    )
                    quarantined += 1
                    continue
                scope["route"] = route_identity(routes_out[0])
                route_field = True
            if cls == "latency" and not route_field:
                out["quarantine"].append(
                    {"id": where, "reason": "latency is route-scoped in v2 and the v1 record does not name a route revision", "record": copy.deepcopy(original)}
                )
                quarantined += 1
                continue

            if cls == "quality_benchmark":
                benchmark = record.get("benchmark")
                if not isinstance(benchmark, dict):
                    out["quarantine"].append({"id": where, "reason": "quality record has no structured benchmark identity", "record": copy.deepcopy(original)})
                    quarantined += 1
                    continue
                for key in ("split", "settings", "denominator"):
                    if key not in benchmark:
                        benchmark[key] = UNRECORDED
                        benchmark_note_used = True
                for key in sorted(set(benchmark) - set(BENCHMARK_KEYS)):
                    benchmark.pop(key)
                record["benchmark_identity_note"] = (
                    "split, settings and denominator were not recorded in v1; ranking is blocked until refreshed"
                )

            problem = _migration_problem(cls, scope)
            if problem:
                out["quarantine"].append({"id": where, "reason": problem, "record": copy.deepcopy(original)})
                quarantined += 1
                continue
            record["scope"] = scope
            destination[field_id] = "route" if route_field else "model"
            if route_field:
                routes_out[0]["fields"][field_id] = record
            else:
                model_out["fields"][field_id] = record
            moved += 1

        for conflict in model.get("conflicts", []) or []:
            field_id = (conflict or {}).get("field")
            target = destination.get(field_id)
            if target == "route":
                routes_out[0]["conflicts"].append(copy.deepcopy(conflict))
            elif target == "model":
                model_out["conflicts"].append(copy.deepcopy(conflict))
            else:
                out["quarantine"].append(
                    {
                        "id": f"models[{model.get('model_key')!r}].conflicts[{field_id!r}]",
                        "reason": "conflict refers to a field that was quarantined",
                        "record": copy.deepcopy(conflict),
                    }
                )
                quarantined += 1

        out["models"].append(model_out)

    if settings_note_used:
        notes.append(MIGRATION_NOTE_SETTINGS)
    if benchmark_note_used:
        notes.append(MIGRATION_NOTE_BENCHMARK)
    out["migrations"].append(
        {
            "from": SCHEMA_STORE_V1,
            "to": SCHEMA_STORE,
            "at": at,
            "models": len(out["models"]),
            "routes": sum(len(model["routes"]) for model in out["models"]),
            "records_moved": moved,
            "quarantined": quarantined,
            "notes": notes,
        }
    )

    errors, _ = validate_store(out)
    if errors:
        raise StoreError("migrated store is still invalid:\n  " + "\n  ".join(errors))
    return out


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def _load_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise StoreError(f"file not found: {path}") from None
    except OSError as exc:
        raise StoreError(f"{path}: cannot read file: {exc.strerror or exc}") from None
    except UnicodeDecodeError as exc:
        raise StoreError(f"{path}: not UTF-8 text: {exc}") from None
    except json.JSONDecodeError as exc:
        raise StoreError(f"{path}: invalid JSON: {exc}") from None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    validate = sub.add_parser("validate", help="check store structure, scope and safety")
    validate.add_argument("store")
    validate.add_argument("--strict", action="store_true", help="treat warnings as failure")

    plan = sub.add_parser("plan", help="plan reuse, targeted refresh, and holds")
    plan.add_argument("store")
    plan.add_argument("--as-of", required=True, help="decision date, YYYY-MM-DD")
    plan.add_argument("--role", action="append", default=None, help="limit to a role id (repeatable)")
    plan.add_argument("--offline", action="store_true", help="never schedule network; stale becomes hold")
    plan.add_argument("--policy", help="JSON file overriding freshness classes")
    plan.add_argument("--generated-at", help="when this plan was written (ISO timestamp); persisted as provenance")
    plan.add_argument("--generated-by", help="optional actor label for the persisted plan provenance")

    ledger = sub.add_parser("ledger", help="append a plan decision and its collection receipt to a JSONL ledger")
    ledger.add_argument("ledger_path")
    ledger.add_argument("--plan", required=True, help="plan JSON produced by the plan command")
    ledger.add_argument("--run-id", required=True, help="unique id for this run")
    ledger.add_argument("--note", default="", help="why anything was collected")
    ledger.add_argument("--receipt", help="observed collection receipt JSON; omit when collection was not observed")

    migrate = sub.add_parser("migrate", help="convert a v1 store into the v2 store explicitly")
    migrate.add_argument("store")
    migrate.add_argument("--out", required=True, help="path for the migrated v2 store")
    migrate.add_argument("--at", required=True, help="migration date, YYYY-MM-DD")

    args = parser.parse_args(argv)
    try:
        if args.command == "ledger":
            receipt = _load_json(args.receipt) if args.receipt else None
            entry = ledger_entry(_load_json(args.plan), args.run_id, args.note, receipt=receipt)
            append_ledger(args.ledger_path, entry)
            observed = "not observed" if entry["collection_receipt"] is None else f"{entry['collection_receipt']['network_calls']} call(s)"
            violation_codes = ",".join(sorted({item["code"] for item in entry["violations"]})) or "none"
            warning_codes = ",".join(sorted({item["code"] for item in entry["warnings"]})) or "none"
            print(
                f"ledger appended: run={args.run_id} planned_network={entry['planned_network_needed']} "
                f"observed_collection={observed} chronology={entry['plan_chronology']} "
                f"plan_compliance={entry['plan_compliance']} violations={violation_codes} warnings={warning_codes} "
                f"reuse={entry['reuse']} refresh={entry['refresh']} hold={entry['hold']}"
            )
            return 0

        if args.command == "migrate":
            migrated = migrate_store(_load_json(args.store), args.at)
            text = json.dumps(migrated, indent=2, ensure_ascii=False) + "\n"
            try:
                Path(args.out).write_text(text, encoding="utf-8")
            except OSError as exc:
                raise StoreError(f"{args.out}: cannot write the migrated store: {exc.strerror or exc}") from None
            log = migrated["migrations"][-1]
            print(
                f"migrated: models={log['models']} routes={log['routes']} records_moved={log['records_moved']} "
                f"quarantined={log['quarantined']} -> {args.out}"
            )
            return 0

        store = _load_json(args.store)
        if args.command == "validate":
            errors, warnings = validate_store(store)
            for warning in warnings:
                print(f"WARN {warning}", file=sys.stderr)
            for error in errors:
                print(f"ERROR {error}", file=sys.stderr)
            if errors or (args.strict and warnings):
                print(f"invalid: {len(errors)} error(s), {len(warnings)} warning(s)", file=sys.stderr)
                return 2
            models = len(store.get("models", []))
            routes = sum(len(model.get("routes", [])) for model in store.get("models", []))
            print(f"valid: {models} model(s), {routes} route(s), {len(store.get('roles', []) or [])} role(s)")
            return 0

        override = _load_json(args.policy) if args.policy else None
        provenance = None
        if args.generated_at or args.generated_by:
            provenance = {}
            if args.generated_at:
                provenance["generated_at"] = args.generated_at
            if args.generated_by:
                provenance["generated_by"] = args.generated_by
        result = build_plan(
            store,
            args.as_of,
            roles=args.role,
            offline=args.offline,
            policy_override=override,
            provenance=provenance,
        )
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0
    except StoreError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
