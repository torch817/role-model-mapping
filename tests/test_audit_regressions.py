"""Regression tests for the quality-audit findings.

Each test names the audit defect it pins. They are written before the fixes:
against the pinned v1.1.0 helper every case below fails or cannot even express
the scenario (schema v1 has no verification date, no route records, no receipt).

Run:
    python3 -m unittest discover -s tests -v
    RMM_HELPER=/path/to/baseline/scripts/evidence_store.py python3 -m unittest tests.test_audit_regressions -v
"""

from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

import support


class ValidatorTests(unittest.TestCase):
    """Audit P1: unknown scope is not compatibility."""

    @classmethod
    def setUpClass(cls):
        cls.m = support.load_helper()

    def test_price_without_route_or_provider_scope_is_rejected(self):
        # v1 only warned here and then reused the price as fresh across a route change.
        store = support.make_store()
        route_field = store["models"][0]["routes"][0]["fields"]["price.input_per_mtok"]
        route_field.pop("scope")
        errors, _ = self.m.validate_store(store)
        self.assertTrue(errors, "a price with no route/provider scope must not validate")
        self.assertTrue(
            any("route" in error and "scope" in error for error in errors),
            f"error must name the missing scope; got {errors}",
        )

    def test_privacy_without_provider_scope_is_rejected(self):
        # v1 emitted only a warning, so a provider policy fact survived a provider move.
        privacy = {
            "field_id": "privacy.training_use",
            "class": "privacy",
            "metric": "training_use_policy",
            "metric_definition": "Whether API content may be used for training.",
            "value": "not used for training by default",
            "unit": "policy statement",
            "conditions": "paid API tier",
            "source": {"url": "https://example.invalid/fictional/privacy", "revision": "policy 2026-03-01"},
            "retrieved": "2026-03-01",
            "as_of": "2026-03-01",
            "scope": {},
            "confidence": "medium",
        }
        store = support.make_store(model_fields={"privacy.training_use": privacy})
        errors, _ = self.m.validate_store(store)
        self.assertTrue(any("scope.provider" in error for error in errors), errors)

    def test_refusal_without_provider_scope_is_rejected(self):
        refusal = {
            "field_id": "refusal.legitimate_task_completion",
            "class": "refusal",
            "metric": "legitimate_task_completion_rate",
            "metric_definition": "Share of legitimate sensitive tasks completed without refusal.",
            "value": 0.92,
            "unit": "fraction of tasks",
            "conditions": "provider filter defaults, region EU",
            "source": {"url": "https://example.invalid/fictional/refusal", "revision": "run 2026-02-01"},
            "retrieved": "2026-02-02",
            "as_of": "2026-02-01",
            "scope": {"model_version": "2026-01-15"},
            "confidence": "low",
        }
        store = support.make_store(model_fields={"refusal.legitimate_task_completion": refusal})
        errors, _ = self.m.validate_store(store)
        self.assertTrue(any("scope.provider" in error for error in errors), errors)

    def test_scope_must_bind_to_the_container_it_lives_in(self):
        store = support.make_store()
        field = store["models"][0]["routes"][0]["fields"]["price.input_per_mtok"]
        field["scope"]["route"]["route_id"] = "another-route"
        errors, _ = self.m.validate_store(store)
        self.assertTrue(any("belongs to route" in error for error in errors), errors)

    def test_older_revision_inside_the_same_route_is_history_not_an_error(self):
        store = support.fixture("store-route-change.json")
        errors, _ = self.m.validate_store(store)
        self.assertEqual(errors, [], errors)

    def test_duplicate_route_identity_with_different_settings_is_rejected(self):
        store = support.make_store()
        clone = copy.deepcopy(store["models"][0]["routes"][0])
        clone["settings"] = {"temperature": 0.9}
        store["models"][0]["routes"].append(clone)
        errors, _ = self.m.validate_store(store)
        self.assertTrue(any("duplicate route identity" in error for error in errors), errors)

    def test_quality_field_may_not_live_on_a_route(self):
        store = support.make_store()
        store["models"][0]["routes"][0]["fields"]["quality_benchmark.coding"] = support.quality_field()
        errors, _ = self.m.validate_store(store)
        self.assertTrue(any("model-level" in error for error in errors), errors)


class FreshnessTests(unittest.TestCase):
    """Audit P1: a successful re-verification of an unchanged value is fresh."""

    @classmethod
    def setUpClass(cls):
        cls.m = support.load_helper()

    def test_reverified_price_is_reused_from_the_verification_date(self):
        field = support.price_field(as_of="2025-01-01", retrieved="2025-01-02", verified="2026-03-09")
        field["verified_method"] = "source revision unchanged"
        store = support.make_store(
            routes=[{"route_id": "standard-serverless", "revision": "r1", "settings": {"temperature": 0.2}, "fields": {"price.input_per_mtok": field}}],
            role_fields=["price.input_per_mtok"],
        )
        plan = self.m.build_plan(store, "2026-03-10")
        self.assertEqual(support.entry_ids(plan["refresh"]), [])
        self.assertEqual(len(plan["reuse"]), 1, plan)
        entry = plan["reuse"][0]
        self.assertEqual(entry["reason"], "reverified")
        self.assertEqual(entry["last_checked"], "2026-03-09")
        self.assertEqual(entry["age_days"], 1)
        self.assertEqual(entry["as_of"], "2025-01-01")

    def test_verification_does_not_rescue_a_value_verified_long_ago(self):
        field = support.price_field(as_of="2026-01-01", retrieved="2026-01-01", verified="2026-01-02")
        store = support.make_store(
            routes=[{"route_id": "standard-serverless", "revision": "r1", "settings": {"temperature": 0.2}, "fields": {"price.input_per_mtok": field}}],
            role_fields=["price.input_per_mtok"],
        )
        plan = self.m.build_plan(store, "2026-03-10")
        self.assertEqual(plan["refresh"][0]["reason"], "stale")
        self.assertEqual(plan["refresh"][0]["age_days"], 67)

    def test_verification_before_retrieval_is_rejected(self):
        field = support.price_field(retrieved="2026-03-05", verified="2026-03-01")
        store = support.make_store(
            routes=[{"route_id": "standard-serverless", "revision": "r1", "settings": {"temperature": 0.2}, "fields": {"price.input_per_mtok": field}}],
        )
        errors, _ = self.m.validate_store(store)
        self.assertTrue(any("verified" in error and "retrieved" in error for error in errors), errors)

    def test_record_verified_after_the_decision_date_is_not_fresh(self):
        field = support.price_field(verified="2026-03-20")
        store = support.make_store(
            routes=[{"route_id": "standard-serverless", "revision": "r1", "settings": {"temperature": 0.2}, "fields": {"price.input_per_mtok": field}}],
            role_fields=["price.input_per_mtok"],
        )
        plan = self.m.build_plan(store, "2026-03-10")
        self.assertEqual(plan["refresh"][0]["reason"], "future_dated")
        self.assertEqual(plan["refresh"][0]["future_field"], "verified")


class RouteIdentityTests(unittest.TestCase):
    """Audit P1/P2: one canonical model, several routes; full route identity."""

    @classmethod
    def setUpClass(cls):
        cls.m = support.load_helper()

    def dual_route_store(self):
        primary = support.route("standard-serverless", "r1", temperature=0.2, reasoning_effort="high")
        secondary = support.route("provider-eu", "r1", temperature=0.2, reasoning_effort="high")
        store = support.make_store(
            routes=[
                {"route_id": primary["route_id"], "revision": primary["revision"], "settings": primary["settings"],
                 "fields": {"price.input_per_mtok": support.price_field(0.9, route_obj=primary)}},
                {"route_id": secondary["route_id"], "revision": secondary["revision"], "settings": secondary["settings"],
                 "fields": {"price.input_per_mtok": support.price_field(1.1, route_obj=secondary)}},
            ],
            role_fields=["quality_benchmark.coding", "price.input_per_mtok"],
        )
        store["roles"][0]["routes"] = {"fictional/atlas-x@2026-01-15": ["standard-serverless@r1", "provider-eu@r1"]}
        return store

    def test_two_routes_of_one_model_do_not_duplicate_quality(self):
        plan = self.m.build_plan(self.dual_route_store(), "2026-03-10")
        self.assertEqual(plan["summary"]["targets"], 3, plan["summary"])
        quality = [e for e in plan["reuse"] if e["field"] == "quality_benchmark.coding"]
        prices = [e for e in plan["reuse"] if e["field"] == "price.input_per_mtok"]
        self.assertEqual(len(quality), 1, "quality must be collected once per model")
        self.assertIsNone(quality[0]["route"])
        self.assertEqual(sorted(e["route"] for e in prices), ["provider-eu@r1", "standard-serverless@r1"])
        self.assertEqual(sorted(e["value"] for e in prices), [0.9, 1.1])

    def test_quality_is_deduplicated_across_roles(self):
        store = self.dual_route_store()
        store["roles"].append(
            {
                "role_id": "reviewer",
                "title": "Independent reviewer",
                "candidate_models": ["fictional/atlas-x@2026-01-15"],
                "routes": {"fictional/atlas-x@2026-01-15": ["provider-eu@r1"]},
                "required_fields": ["quality_benchmark.coding"],
            }
        )
        plan = self.m.build_plan(store, "2026-03-10")
        quality = [e for e in plan["reuse"] if e["field"] == "quality_benchmark.coding"]
        self.assertEqual(len(quality), 1)
        self.assertEqual(quality[0]["roles"], ["executor", "reviewer"])

    def test_ambiguous_route_choice_holds_instead_of_guessing(self):
        store = self.dual_route_store()
        store["roles"][0].pop("routes")
        plan = self.m.build_plan(store, "2026-03-10")
        held = [e for e in plan["hold"] if e["field"] == "price.input_per_mtok"]
        self.assertEqual(len(held), 1, plan["hold"])
        self.assertEqual(held[0]["reason"], "route_selection_required")
        self.assertEqual(plan["planned_network_needed"], False)

    def test_same_revision_different_settings_invalidates_a_route_price(self):
        old = support.route("standard-serverless", "r1", temperature=0.2, reasoning_effort="high")
        store = support.make_store(
            routes=[{"route_id": "standard-serverless", "revision": "r1",
                     "settings": {"temperature": 0.7, "reasoning_effort": "high"},
                     "fields": {"price.input_per_mtok": support.price_field(route_obj=old)}}],
            role_fields=["price.input_per_mtok"],
        )
        plan = self.m.build_plan(store, "2026-03-10")
        entry = plan["refresh"][0]
        self.assertEqual(entry["reason"], "scope_changed")
        self.assertEqual(entry["scope_key"], "route")
        self.assertIn("settings", entry["route_changed"])

    def test_price_recorded_on_another_route_is_missing_on_the_chosen_one(self):
        primary = support.route("standard-serverless", "r1", temperature=0.2)
        secondary = support.route("provider-eu", "r1", temperature=0.2)
        store = support.make_store(
            routes=[
                {"route_id": primary["route_id"], "revision": "r1", "settings": primary["settings"], "fields": {}},
                {"route_id": secondary["route_id"], "revision": "r1", "settings": secondary["settings"],
                 "fields": {"price.input_per_mtok": support.price_field(1.1, route_obj=secondary)}},
            ],
            role_fields=["price.input_per_mtok"],
        )
        store["roles"][0]["routes"] = {"fictional/atlas-x@2026-01-15": ["standard-serverless@r1"]}
        plan = self.m.build_plan(store, "2026-03-10")
        self.assertEqual(
            [e["entry_id"] for e in plan["refresh"]],
            ["fictional/atlas-x@2026-01-15|standard-serverless@r1|price.input_per_mtok"],
        )
        self.assertEqual(plan["refresh"][0]["reason"], "missing_required_evidence")

    def test_route_price_wins_over_a_model_level_provider_price(self):
        primary = support.route("standard-serverless", "r1", temperature=0.2)
        provider_price = support.price_field(0.5, route_obj=primary)
        provider_price["scope"] = {"provider": "fictional"}
        store = support.make_store(
            model_fields={"price.input_per_mtok": provider_price, "quality_benchmark.coding": support.quality_field()},
            routes=[{"route_id": primary["route_id"], "revision": "r1", "settings": primary["settings"],
                     "fields": {"price.input_per_mtok": support.price_field(0.9, route_obj=primary)}}],
            role_fields=["price.input_per_mtok"],
        )
        plan = self.m.build_plan(store, "2026-03-10")
        self.assertEqual(len(plan["reuse"]), 1)
        self.assertEqual(plan["reuse"][0]["route"], "standard-serverless@r1")
        self.assertEqual(plan["reuse"][0]["value"], 0.9)

    def test_route_scoped_capability_follows_its_route(self):
        old = support.route("standard-serverless", "r1", temperature=0.2)
        capability = {
            "field_id": "capability_limit.context_window",
            "class": "capability_limit",
            "metric": "max_context_tokens",
            "metric_definition": "Documented maximum context for this endpoint.",
            "value": 200000,
            "unit": "tokens",
            "conditions": "documented limit, standard endpoint",
            "source": {"url": "https://example.invalid/fictional/models/atlas-x", "revision": "model card 2026-01-15"},
            "retrieved": "2026-02-20",
            "as_of": "2026-02-20",
            "scope": {"model_version": "2026-01-15", "route": {"route_id": old["route_id"], "revision": old["revision"], "settings": old["settings"]}},
            "confidence": "high",
        }
        store = support.make_store(
            routes=[{"route_id": "standard-serverless", "revision": "r1", "settings": {"temperature": 0.9},
                     "fields": {"capability_limit.context_window": capability}}],
            role_fields=["capability_limit.context_window"],
        )
        plan = self.m.build_plan(store, "2026-03-10")
        self.assertEqual(plan["refresh"][0]["reason"], "scope_changed")
        self.assertEqual(plan["refresh"][0]["scope_key"], "route")


class PolicyTypeTests(unittest.TestCase):
    """Audit: a non-numeric max_age_days crashed with TypeError instead of exit 2."""

    @classmethod
    def setUpClass(cls):
        cls.m = support.load_helper()

    def old_price_store(self):
        field = support.price_field(as_of="2025-01-01", retrieved="2025-01-02")
        return support.make_store(
            routes=[{"route_id": "standard-serverless", "revision": "r1", "settings": {"temperature": 0.2}, "fields": {"price.input_per_mtok": field}}],
            role_fields=["price.input_per_mtok"],
        )

    def test_string_max_age_is_a_store_error_not_a_type_error(self):
        with self.assertRaises(self.m.StoreError) as caught:
            self.m.build_plan(self.old_price_store(), "2026-03-10", policy_override={"price": {"max_age_days": "forever"}})
        self.assertIn("max_age_days", str(caught.exception))

    def test_unlimited_is_the_supported_no_expiry_form(self):
        plan = self.m.build_plan(self.old_price_store(), "2026-03-10", policy_override={"price": {"max_age_days": "unlimited"}})
        self.assertEqual(plan["refresh"], [])
        self.assertEqual(plan["reuse"][0]["reason"], "policy_unlimited")

    def test_boolean_is_not_accepted_as_a_day_count(self):
        with self.assertRaises(self.m.StoreError):
            self.m.build_plan(self.old_price_store(), "2026-03-10", policy_override={"price": {"max_age_days": True}})

    def test_policy_file_round_trip_reaches_exit_code_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            store_path = tmp / "store.json"
            policy_path = tmp / "policy.json"
            store_path.write_text(json.dumps(self.old_price_store()), encoding="utf-8")
            policy_path.write_text(json.dumps({"price": {"max_age_days": "forever"}}), encoding="utf-8")
            code = self.m.main(["plan", str(store_path), "--as-of", "2026-03-10", "--policy", str(policy_path)])
            self.assertEqual(code, 2)


class LedgerReceiptTests(unittest.TestCase):
    """Audit P2: a plan is not evidence that no network call happened."""

    @classmethod
    def setUpClass(cls):
        cls.m = support.load_helper()

    def test_plan_names_planned_network_and_never_claims_observed_collection(self):
        store = support.fixture("store-fresh.json")
        plan = self.m.build_plan(store, "2026-03-10", roles=["planner"])
        self.assertIn("planned_network_needed", plan)
        self.assertNotIn("network_needed", plan)
        entry = self.m.ledger_entry(plan, "run-plan-only")
        self.assertFalse(entry["planned_network_needed"])
        self.assertIsNone(entry["collection_receipt"])
        self.assertNotIn("network", entry)

    def test_ledger_records_an_observed_receipt(self):
        store = support.fixture("store-fresh.json")
        plan = self.m.build_plan(store, "2026-03-10", roles=["planner"])
        receipt = {
            "schema": "role-model-collection-receipt/v1",
            "observed_at": "2026-03-10",
            "network_calls": 0,
            "method": "agent read the local project artifact, no HTTP",
            "fields": [],
        }
        entry = self.m.ledger_entry(plan, "run-with-receipt", receipt=receipt)
        self.assertEqual(entry["collection_receipt"]["network_calls"], 0)

    def test_receipt_cannot_claim_fetched_fields_with_zero_calls(self):
        store = support.fixture("store-fresh.json")
        plan = self.m.build_plan(store, "2026-03-10", roles=["planner"])
        receipt = {
            "schema": "role-model-collection-receipt/v1",
            "observed_at": "2026-03-10",
            "network_calls": 0,
            "method": "unknown",
            "fields": ["fictional/atlas-x@2026-01-15|-|quality_benchmark.agentic"],
        }
        with self.assertRaises(self.m.StoreError):
            self.m.ledger_entry(plan, "run-bad-receipt", receipt=receipt)

    def test_unplanned_collection_is_recorded_as_such(self):
        store = support.fixture("store-fresh.json")
        plan = self.m.build_plan(store, "2026-03-10", roles=["planner"])
        receipt = {
            "schema": "role-model-collection-receipt/v1",
            "observed_at": "2026-03-10",
            "network_calls": 2,
            "method": "agent fetched two pricing pages",
            "fields": [],
        }
        entry = self.m.ledger_entry(plan, "run-extra", receipt=receipt)
        self.assertTrue(entry["unplanned_collection"])


class BenchmarkIdentityTests(unittest.TestCase):
    """Audit: name/version/harness/n alone let different splits look comparable."""

    @classmethod
    def setUpClass(cls):
        cls.m = support.load_helper()

    def test_identity_requires_split_settings_and_denominator(self):
        field = support.quality_field()
        del field["benchmark"]["split"]
        store = support.make_store(model_fields={"quality_benchmark.coding": field})
        errors, _ = self.m.validate_store(store)
        self.assertTrue(any("benchmark.split" in error for error in errors), errors)

    def test_unrecorded_split_is_unknown_not_ok(self):
        a = support.quality_field()
        a["benchmark"]["split"] = "unrecorded"
        b = support.quality_field(model_version="2026-02-01")
        b["benchmark"]["split"] = "unrecorded"
        store = support.make_store(model_fields={"quality_benchmark.coding": a})
        store["models"].append(
            {
                "model_key": "fictional/atlas-mini@2026-02-01",
                "provider": "fictional",
                "model_id": "atlas-mini",
                "version": "2026-02-01",
                "fields": {"quality_benchmark.coding": b},
                "routes": [],
            }
        )
        store["roles"][0]["candidate_models"].append("fictional/atlas-mini@2026-02-01")
        plan = self.m.build_plan(store, "2026-03-10")
        self.assertEqual(plan["comparability"]["quality_benchmark.coding"]["status"], "unknown")
        self.assertFalse(any("qualified" in warning.lower() for warning in plan["warnings"]))

    def test_different_settings_are_a_mismatch(self):
        a = support.quality_field()
        b = support.quality_field(model_version="2026-02-01")
        b["benchmark"]["settings"] = "temperature=0.2;reasoning=high"
        store = support.make_store(model_fields={"quality_benchmark.coding": a})
        store["models"].append(
            {
                "model_key": "fictional/atlas-mini@2026-02-01",
                "provider": "fictional",
                "model_id": "atlas-mini",
                "version": "2026-02-01",
                "fields": {"quality_benchmark.coding": b},
                "routes": [],
            }
        )
        store["roles"][0]["candidate_models"].append("fictional/atlas-mini@2026-02-01")
        plan = self.m.build_plan(store, "2026-03-10")
        self.assertEqual(plan["comparability"]["quality_benchmark.coding"]["status"], "mismatch")


class BenchmarkIdentityRequiredTests(unittest.TestCase):
    """Audit F3: a quality record without a structured benchmark identity fails closed.

    Migration already quarantines this shape; validation and planning must not
    accept it as reusable, comparable, or rankable evidence.
    """

    @classmethod
    def setUpClass(cls):
        cls.m = support.load_helper()

    def identityless_store(self, values=(66.1, 72.4)):
        fields = {"quality_benchmark.coding": support.quality_field(value=values[0])}
        fields["quality_benchmark.coding"].pop("benchmark")
        store = support.make_store(model_fields=fields, role_fields=["quality_benchmark.coding"])
        for index, value in enumerate(values[1:], start=2):
            version = f"2026-02-0{index - 1}"
            field = support.quality_field(value=value, model_version=version)
            field.pop("benchmark")
            model_key = f"fictional/atlas-{index}@{version}"
            store["models"].append(
                {
                    "model_key": model_key,
                    "provider": "fictional",
                    "model_id": f"atlas-{index}",
                    "version": version,
                    "fields": {"quality_benchmark.coding": field},
                    "routes": [],
                }
            )
            store["roles"][0]["candidate_models"].append(model_key)
        return store

    def test_missing_benchmark_identity_is_a_validation_error(self):
        store = self.identityless_store(values=(66.1,))
        errors, _ = self.m.validate_store(store)
        self.assertTrue(
            any("benchmark" in error and "structured identity" in error for error in errors),
            errors,
        )

    def test_missing_identity_fails_validate_and_strict_alike(self):
        store = self.identityless_store(values=(66.1,))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "store.json"
            path.write_text(json.dumps(store), encoding="utf-8")
            self.assertEqual(self.m.main(["validate", str(path)]), 2)
            self.assertEqual(self.m.main(["validate", str(path), "--strict"]), 2)

    def test_missing_identity_is_not_plannable_for_one_or_two_models(self):
        for values in ((66.1,), (66.1, 72.4)):
            store = self.identityless_store(values=values)
            with self.assertRaises(self.m.StoreError):
                self.m.build_plan(store, "2026-03-10")

    def test_two_models_without_identity_are_both_named(self):
        store = self.identityless_store(values=(66.1, 72.4))
        errors, _ = self.m.validate_store(store)
        named = [error for error in errors if "quality_benchmark.coding" in error and "structured identity" in error]
        self.assertEqual(len(named), 2, errors)
        self.assertTrue(any(error.startswith("models[0]") for error in named), named)
        self.assertTrue(any(error.startswith("models[1]") for error in named), named)

    def test_comparability_labels_a_missing_identity_unknown_not_absent(self):
        entries = [
            {
                "field": "quality_benchmark.coding",
                "class": "quality_benchmark",
                "model_key": "fictional/atlas-x@2026-01-15",
                "value": 66.1,
                "unit": "percent of tasks passed",
            },
            {
                "field": "quality_benchmark.coding",
                "class": "quality_benchmark",
                "model_key": "fictional/atlas-mini@2026-02-01",
                "value": 72.4,
                "unit": "percent of tasks passed",
            },
        ]
        report = self.m._comparability(entries)["quality_benchmark.coding"]
        self.assertEqual(report["status"], "unknown")
        self.assertFalse(report["rank_eligible"])
        self.assertEqual(report["identities"], [{}])
        self.assertEqual(report["groups"][0]["identity"], {})

    def _identity_entries(self, first_benchmark, second_benchmark):
        return [
            {
                "field": "quality_benchmark.coding",
                "class": "quality_benchmark",
                "model_key": "fictional/atlas-x@2026-01-15",
                "value": 66.1,
                "unit": "percent of tasks passed",
                **({"benchmark": first_benchmark} if first_benchmark is not None else {}),
            },
            {
                "field": "quality_benchmark.coding",
                "class": "quality_benchmark",
                "model_key": "fictional/atlas-mini@2026-02-01",
                "value": 72.4,
                "unit": "percent of tasks passed",
                **({"benchmark": second_benchmark} if second_benchmark is not None else {}),
            },
        ]

    def test_mixed_identity_is_unknown_not_a_mismatch(self):
        # One entry carries a full identity, the other none: the identity is
        # unknown, so it is not a definite difference between two known ones.
        entries = self._identity_entries(support.quality_field()["benchmark"], None)
        report = self.m._comparability(entries)["quality_benchmark.coding"]
        self.assertEqual(report["status"], "unknown")
        self.assertFalse(report["rank_eligible"])
        self.assertNotIn("differences", report)

    def test_complete_but_different_identities_are_still_a_mismatch(self):
        # Control: the unknown label must not flatten a real identity conflict.
        first = support.quality_field()["benchmark"]
        second = support.quality_field()["benchmark"]
        second["settings"] = "temperature=0.2;reasoning=high"
        entries = self._identity_entries(first, second)
        report = self.m._comparability(entries)["quality_benchmark.coding"]
        self.assertEqual(report["status"], "mismatch")
        self.assertFalse(report["rank_eligible"])
        self.assertIn("settings", report["differences"])

    def test_nonbenchmark_evidence_still_validates(self):
        store = support.make_store(model_fields={}, role_fields=["price.input_per_mtok"])
        errors, _ = self.m.validate_store(store)
        self.assertEqual(errors, [])


class MigrationTests(unittest.TestCase):
    """Audit: old evidence must survive an explicit migration, not reinterpretation."""

    @classmethod
    def setUpClass(cls):
        cls.m = support.load_helper()

    def v1_store(self):
        return {
            "schema": "role-model-evidence-store/v1",
            "store_id": "fictional-legacy",
            "example_only": True,
            "models": [
                {
                    "model_key": "fictional/atlas-x@2026-01-15",
                    "provider": "fictional",
                    "model_id": "atlas-x",
                    "version": "2026-01-15",
                    "route": {"route_id": "standard-serverless", "revision": "r1", "settings": "temperature 0.2"},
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
                            "source": {"url": "https://example.invalid/fictional/pricing", "revision": "pricing page 2026-03-05"},
                            "retrieved": "2026-03-05",
                            "as_of": "2026-03-05",
                            "scope": {"route_revision": "r1"},
                            "confidence": "high",
                        },
                        "privacy.training_use": {
                            "field_id": "privacy.training_use",
                            "class": "privacy",
                            "metric": "training_use_policy",
                            "metric_definition": "Whether API content may be used for training.",
                            "value": "not used for training",
                            "unit": "policy statement",
                            "conditions": "paid tier",
                            "source": {"url": "https://example.invalid/fictional/privacy", "revision": "policy"},
                            "retrieved": "2026-03-01",
                            "as_of": "2026-03-01",
                            "scope": {},
                            "confidence": "medium",
                        },
                    },
                }
            ],
            "roles": [
                {
                    "role_id": "executor",
                    "candidate_models": ["fictional/atlas-x@2026-01-15"],
                    "required_fields": ["quality_benchmark.coding", "price.input_per_mtok"],
                }
            ],
        }

    def migrated(self):
        return self.m.migrate_store(copy.deepcopy(self.v1_store()), at="2026-03-10")

    def test_v1_is_refused_by_validation_with_a_migration_hint(self):
        errors, _ = self.m.validate_store(self.v1_store())
        self.assertTrue(any("migrate" in error for error in errors), errors)

    def test_migrated_store_validates(self):
        errors, _ = self.m.validate_store(self.migrated())
        self.assertEqual(errors, [])

    def test_values_are_preserved_verbatim(self):
        migrated = self.migrated()
        model = migrated["models"][0]
        self.assertEqual(model["fields"]["quality_benchmark.coding"]["value"], 66.1)
        price = model["routes"][0]["fields"]["price.input_per_mtok"]
        self.assertEqual(price["value"], 0.9)
        self.assertEqual(price["as_of"], "2026-03-05")

    def test_route_scope_is_rewritten_to_the_full_identity(self):
        route = self.migrated()["models"][0]["routes"][0]
        self.assertEqual(route["settings"], {"legacy_descriptor": "temperature 0.2"})
        scope = route["fields"]["price.input_per_mtok"]["scope"]["route"]
        self.assertEqual(scope, {"route_id": "standard-serverless", "revision": "r1", "settings": {"legacy_descriptor": "temperature 0.2"}})

    def test_unscoped_record_is_quarantined_not_reinterpreted(self):
        migrated = self.migrated()
        self.assertNotIn("privacy.training_use", migrated["models"][0]["fields"])
        self.assertEqual(len(migrated["quarantine"]), 1)
        self.assertEqual(migrated["quarantine"][0]["record"]["value"], "not used for training")

    def test_benchmark_components_are_marked_unrecorded(self):
        benchmark = self.migrated()["models"][0]["fields"]["quality_benchmark.coding"]["benchmark"]
        self.assertEqual(benchmark["split"], "unrecorded")
        self.assertEqual(benchmark["settings"], "unrecorded")
        self.assertEqual(benchmark["denominator"], "unrecorded")

    def test_migration_is_logged_and_input_is_not_mutated(self):
        original = self.v1_store()
        snapshot = copy.deepcopy(original)
        migrated = self.m.migrate_store(original, at="2026-03-10")
        self.assertEqual(original, snapshot, "migration must not mutate its input")
        log = migrated["migrations"][-1]
        self.assertEqual(log["from"], "role-model-evidence-store/v1")
        self.assertEqual(log["to"], "role-model-evidence-store/v2")
        self.assertEqual(log["at"], "2026-03-10")
        self.assertEqual(log["quarantined"], 1)


if __name__ == "__main__":
    unittest.main()
