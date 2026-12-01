"""Shared helpers for the deterministic test suite.

The helper under test is loaded from ``RMM_HELPER`` when set, otherwise from
``<skill root>/scripts/evidence_store.py``. That lets the same tests run against
a pinned baseline copy for before/after comparison.

Standard library only; no network, no writes outside a temporary directory.
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "evals" / "fixtures"
SCENARIOS = Path(__file__).resolve().parent / "fixtures"


def helper_path() -> Path:
    override = os.environ.get("RMM_HELPER")
    if override:
        return Path(override).expanduser().resolve()
    return ROOT / "scripts" / "evidence_store.py"


def load_helper(name="evidence_store_under_test"):
    path = helper_path()
    if not path.is_file():
        raise FileNotFoundError(f"helper not found: {path}")
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def load_economics():
    """Load scripts/economics.py from this skill tree (never from the baseline)."""
    path = ROOT / "scripts" / "economics.py"
    if not path.is_file():
        raise FileNotFoundError(f"economics helper not found: {path}")
    spec = importlib.util.spec_from_file_location("economics_under_test", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["economics_under_test"] = module
    spec.loader.exec_module(module)
    return module


def fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def entry_ids(entries):
    return sorted(entry["entry_id"] for entry in entries)


def scenario(name):
    """A fictional store + plan provenance + receipt + expected findings."""
    return json.loads((SCENARIOS / name).read_text(encoding="utf-8"))


def scenario_names():
    return sorted(path.name for path in SCENARIOS.glob("scenario-*.json"))


def codes(findings):
    return sorted(item["code"] for item in findings)


def plan(module, store, as_of, **kwargs):
    return module.build_plan(store, as_of, **kwargs)


def route(route_id="standard-serverless", revision="r1", **settings):
    if not settings:
        settings = {"temperature": 0.2}
    return {"route_id": route_id, "revision": revision, "settings": settings}


def scope_route(route_obj):
    return {
        "route": {
            "route_id": route_obj["route_id"],
            "revision": route_obj["revision"],
            "settings": route_obj["settings"],
        }
    }


def quality_field(value=66.1, model_version="2026-01-15", **overrides):
    field = {
        "field_id": "quality_benchmark.coding",
        "class": "quality_benchmark",
        "metric": "coding_task_pass_rate",
        "metric_definition": "Share of fictional patch tasks passing hidden tests.",
        "value": value,
        "unit": "percent of tasks passed",
        "conditions": "harness v3, 40 fictional tasks, single attempt",
        "source": {"url": "https://example.invalid/fictional/bench-coding-v3", "revision": "bench-coding-v3 / 2026-02-19"},
        "retrieved": "2026-02-20",
        "as_of": "2026-02-19",
        "scope": {"model_version": model_version},
        "confidence": "medium",
        "benchmark": {
            "name": "fictional-patch-pass",
            "version": "v2",
            "harness": "fictional-code-harness v3",
            "split": "test",
            "settings": "temperature=0.2;reasoning=medium",
            "denominator": "tasks attempted",
            "n": 40,
        },
    }
    field.update(overrides)
    return field


def price_field(value=0.9, route_obj=None, **overrides):
    field = {
        "field_id": "price.input_per_mtok",
        "class": "price",
        "metric": "list_price_input",
        "metric_definition": "Published list price per 1M uncached input tokens, standard tier.",
        "value": value,
        "unit": "USD per 1M input tokens",
        "conditions": "standard tier, no cache, no batch discount",
        "source": {"url": "https://example.invalid/fictional/pricing", "revision": "pricing page 2026-03-05"},
        "retrieved": "2026-03-05",
        "as_of": "2026-03-05",
        "scope": scope_route(route_obj or route()),
        "confidence": "high",
    }
    field.update(overrides)
    return field


def make_store(model_fields=None, routes=None, role_fields=None, roles=None, **overrides):
    """One fictional model with explicit model-level and route-level fields."""
    route_obj = route()
    store = {
        "schema": "role-model-evidence-store/v2",
        "store_id": "fictional-probe-store",
        "example_only": True,
        "models": [
            {
                "model_key": "fictional/atlas-x@2026-01-15",
                "provider": "fictional",
                "model_id": "atlas-x",
                "version": "2026-01-15",
                "fields": model_fields if model_fields is not None else {"quality_benchmark.coding": quality_field()},
                "routes": routes
                if routes is not None
                else [{"route_id": route_obj["route_id"], "revision": route_obj["revision"], "settings": route_obj["settings"], "fields": {"price.input_per_mtok": price_field(route_obj=route_obj)}}],
            }
        ],
        "roles": roles
        if roles is not None
        else [
            {
                "role_id": "executor",
                "title": "Patch executor working from a planner handoff",
                "candidate_models": ["fictional/atlas-x@2026-01-15"],
                "required_fields": role_fields or ["quality_benchmark.coding", "price.input_per_mtok"],
            }
        ],
    }
    store.update(overrides)
    return store
