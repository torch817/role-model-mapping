#!/usr/bin/env python3
"""Run the same four audit probes against a pinned helper copy.

Usage:
    python3 tests/compare_baseline.py --module /path/to/skill/scripts/evidence_store.py

The script prints one JSON object. It does not write into the module's skill
directory and makes no network calls. Run it once per helper (baseline,
candidate) and compare the ``probes`` block: the task is semantically the same
on both sides, expressed in the schema that helper supports.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path


def load(path):
    spec = importlib.util.spec_from_file_location("helper_under_probe", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["helper_under_probe"] = module
    spec.loader.exec_module(module)
    return module


def v1_store(price_scope, route_revision="r1", extra_models=None, route_id="standard-serverless",
             price_as_of="2025-01-01", price_retrieved="2026-03-10"):
    store = {
        "schema": "role-model-evidence-store/v1",
        "store_id": "fictional-probe",
        "example_only": True,
        "models": [
            {
                "model_key": "fictional/atlas-x@2026-01-15",
                "provider": "fictional",
                "model_id": "atlas-x",
                "version": "2026-01-15",
                "route": {"route_id": route_id, "revision": route_revision, "settings": "temperature 0.2"},
                "fields": {
                    "quality_benchmark.coding": {
                        "field_id": "quality_benchmark.coding",
                        "class": "quality_benchmark",
                        "metric": "coding_task_pass_rate",
                        "metric_definition": "Share of fictional patch tasks passing hidden tests.",
                        "value": 66.1,
                        "unit": "percent of tasks passed",
                        "conditions": "harness v3",
                        "source": {"url": "https://example.invalid/fictional/bench", "revision": "bench v3"},
                        "retrieved": "2026-02-20",
                        "as_of": "2026-02-19",
                        "scope": {"model_version": "2026-01-15"},
                        "confidence": "medium",
                        "benchmark": {"name": "fictional-patch-pass", "version": "v2", "harness": "code-harness v3", "n": 40},
                    },
                    "price.input_per_mtok": {
                        "field_id": "price.input_per_mtok",
                        "class": "price",
                        "metric": "list_price_input",
                        "metric_definition": "Published list price per 1M uncached input tokens.",
                        "value": 0.9,
                        "unit": "USD per 1M input tokens",
                        "conditions": "standard tier",
                        "source": {"url": "https://example.invalid/fictional/pricing", "revision": "pricing"},
                        "retrieved": price_retrieved,
                        "as_of": price_as_of,
                        "scope": price_scope,
                        "confidence": "high",
                    },
                },
            }
        ],
        "roles": [
            {
                "role_id": "executor",
                "candidate_models": ["fictional/atlas-x@2026-01-15"],
                "required_fields": ["price.input_per_mtok", "quality_benchmark.coding"],
            }
        ],
    }
    if extra_models:
        store["models"].extend(extra_models)
    return store


def v2_store(price_scope, route_revision="r1", second_route=False, verified=None, route_id="standard-serverless",
             price_as_of="2025-01-01", price_retrieved="2026-03-10"):
    route = {
        "route_id": route_id,
        "revision": route_revision,
        "settings": {"temperature": 0.2},
        "fields": {
            "price.input_per_mtok": {
                "field_id": "price.input_per_mtok",
                "class": "price",
                "metric": "list_price_input",
                "metric_definition": "Published list price per 1M uncached input tokens.",
                "value": 0.9,
                "unit": "USD per 1M input tokens",
                "conditions": "standard tier",
                "source": {"url": "https://example.invalid/fictional/pricing", "revision": "pricing"},
                "retrieved": price_retrieved,
                "as_of": price_as_of,
                "scope": price_scope(route={"route_id": route_id, "revision": route_revision, "settings": {"temperature": 0.2}}) if callable(price_scope) else price_scope,
                "confidence": "high",
            }
        },
    }
    if verified:
        route["fields"]["price.input_per_mtok"]["verified"] = verified
    model = {
        "model_key": "fictional/atlas-x@2026-01-15",
        "provider": "fictional",
        "model_id": "atlas-x",
        "version": "2026-01-15",
        "fields": {
            "quality_benchmark.coding": {
                "field_id": "quality_benchmark.coding",
                "class": "quality_benchmark",
                "metric": "coding_task_pass_rate",
                "metric_definition": "Share of fictional patch tasks passing hidden tests.",
                "value": 66.1,
                "unit": "percent of tasks passed",
                "conditions": "harness v3",
                "source": {"url": "https://example.invalid/fictional/bench", "revision": "bench v3"},
                "retrieved": "2026-02-20",
                "as_of": "2026-02-19",
                "scope": {"model_version": "2026-01-15"},
                "confidence": "medium",
                "benchmark": {
                    "name": "fictional-patch-pass",
                    "version": "v2",
                    "harness": "code-harness v3",
                    "split": "test",
                    "settings": "temperature=0.2",
                    "denominator": "tasks attempted",
                    "n": 40,
                },
            }
        },
        "routes": [route],
    }
    if second_route:
        model["routes"].append(
            {
                "route_id": "provider-eu",
                "revision": "r1",
                "settings": {"temperature": 0.2},
                "fields": {
                    "price.input_per_mtok": dict(
                        route["fields"]["price.input_per_mtok"],
                        value=1.1,
                        scope={"route": {"route_id": "provider-eu", "revision": "r1", "settings": {"temperature": 0.2}}},
                    )
                },
            }
        )
        model["routes"][0]["fields"]["price.input_per_mtok"]["scope"] = {
            "route": {"route_id": "standard-serverless", "revision": "r1", "settings": {"temperature": 0.2}}
        }
    roles = [
        {
            "role_id": "executor",
            "candidate_models": ["fictional/atlas-x@2026-01-15"],
            "required_fields": ["price.input_per_mtok", "quality_benchmark.coding"],
        }
    ]
    if second_route:
        roles[0]["routes"] = {"fictional/atlas-x@2026-01-15": ["standard-serverless@r1", "provider-eu@r1"]}
    return {
        "schema": "role-model-evidence-store/v2",
        "store_id": "fictional-probe",
        "example_only": True,
        "models": [model],
        "roles": roles,
    }


def run(path):
    module = load(path)
    version = "v1" if str(module.SCHEMA_STORE).endswith("/v1") else "v2"
    result = {"module": str(path), "schema": module.SCHEMA_STORE, "probes": {}}

    # P1a: an unchanged value re-checked recently. v1 can only record `retrieved`.
    if version == "v1":
        store = v1_store(price_scope={"route_revision": "r1"})
    else:
        store = v2_store(price_scope=lambda route: {"route": route}, verified="2026-03-10", price_retrieved="2025-01-02")
    plan = module.build_plan(store, "2026-03-10", roles=["executor"])
    price = [e for e in plan.get("reuse", []) + plan.get("refresh", []) + plan.get("hold", []) if "price" in e.get("field", "")]
    result["probes"]["reverified_price"] = {"bucket": "refresh" if price and price[0] in plan.get("refresh", []) else "reuse", "entry": price[0] if price else None}

    # P1b: price scope removed, route revision moved to r2.
    if version == "v1":
        store = v1_store(price_scope={}, route_revision="r2", price_as_of="2026-03-05", price_retrieved="2026-03-05")
        errors, warnings = module.validate_store(store)
        plan = module.build_plan(store, "2026-03-10", roles=["executor"]) if not errors else None
        price = None if plan is None else [e for e in plan["reuse"] if "price" in e["field"]]
        result["probes"]["missing_route_scope"] = {"errors": len(errors), "warnings": len(warnings), "reused_as": price[0]["reason"] if price else None}
    else:
        store = v2_store(price_scope={}, route_revision="r2", price_as_of="2026-03-05", price_retrieved="2026-03-05")
        errors, warnings = module.validate_store(store)
        result["probes"]["missing_route_scope"] = {"errors": len(errors), "warnings": len(warnings), "errors_sample": errors[:2]}

    # P1c: the same canonical model behind two routes.
    if version == "v1":
        clone = json.loads(json.dumps(v1_store(price_scope={"route_revision": "r1"})["models"][0]))
        clone["route"] = {"route_id": "provider-eu", "revision": "r1", "settings": "temperature 0.2"}
        store = v1_store(price_scope={"route_revision": "r1"}, extra_models=[clone])
        errors, _ = module.validate_store(store)
        result["probes"]["dual_route"] = {"errors": errors, "plan": None}
    else:
        store = v2_store(price_scope=lambda route: {"route": route}, second_route=True)
        errors, _ = module.validate_store(store)
        plan = module.build_plan(store, "2026-03-10", roles=["executor"]) if not errors else None
        result["probes"]["dual_route"] = {
            "errors": errors,
            "targets": plan["summary"]["targets"] if plan else None,
            "price_entries": [e["entry_id"] for e in plan["reuse"] if "price" in e["field"]] if plan else None,
        }

    # P2: a non-numeric max_age_days.
    store = v1_store(price_scope={"route_revision": "r1"}) if version == "v1" else v2_store(price_scope=lambda route: {"route": route})
    try:
        module.build_plan(store, "2026-03-10", roles=["executor"], policy_override={"price": {"max_age_days": "forever"}})
        outcome = "accepted"
    except module.StoreError as exc:
        outcome = f"StoreError: {exc}"
    except Exception as exc:  # noqa: BLE001 - the probe records the actual failure type
        outcome = f"{type(exc).__name__}: {exc}"
    result["probes"]["policy_type"] = outcome

    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--module", required=True, help="path to scripts/evidence_store.py")
    args = parser.parse_args(argv)
    print(json.dumps(run(Path(args.module)), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
