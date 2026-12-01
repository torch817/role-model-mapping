"""Behavioural tests for the evidence planner on fictional fixtures."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

import support


class PlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = support.load_helper()

    def test_fresh_fixture_reuses_everything(self):
        store = support.fixture("store-fresh.json")
        errors, _ = self.m.validate_store(store)
        self.assertEqual(errors, [])
        plan = self.m.build_plan(store, "2026-03-10")
        self.assertEqual(plan["summary"]["targets"], 12)
        self.assertEqual(plan["summary"]["reuse"], 12)
        self.assertEqual(plan["refresh"], [])
        self.assertEqual(plan["hold"], [])
        self.assertFalse(plan["planned_network_needed"])
        self.assertGreaterEqual(plan["summary"]["shared_across_roles"], 4)

    def test_role_filter_limits_targets(self):
        store = support.fixture("store-fresh.json")
        plan = self.m.build_plan(store, "2026-03-10", roles=["planner"])
        self.assertEqual(plan["summary"]["targets"], 4)
        self.assertEqual(plan["roles"], ["planner"])

    def test_unknown_role_is_an_error(self):
        store = support.fixture("store-fresh.json")
        with self.assertRaises(self.m.StoreError):
            self.m.build_plan(store, "2026-03-10", roles=["nope"])

    def test_stale_missing_and_conflict_are_targeted(self):
        store = support.fixture("store-stale.json")
        plan = self.m.build_plan(store, "2026-03-10", roles=["reviewer"])
        reasons = {entry["entry_id"]: entry["reason"] for entry in plan["refresh"]}
        self.assertEqual(reasons["fictional/nova-l@2026-02-10|standard-serverless@r1|price.input_per_mtok"], "stale")
        self.assertEqual(reasons["fictional/nova-l@2026-02-10|-|privacy.training_use"], "missing_required_evidence")
        self.assertEqual(reasons["fictional/nova-l@2026-02-10|-|capability_limit.context_window"], "unresolved_conflict")
        self.assertEqual(len(plan["conflicts"]), 1)
        self.assertTrue(plan["planned_network_needed"])

    def test_offline_turns_unknowns_into_holds(self):
        store = support.fixture("store-stale.json")
        plan = self.m.build_plan(store, "2026-03-10", roles=["reviewer"], offline=True)
        self.assertEqual(plan["refresh"], [])
        self.assertEqual(len(plan["hold"]), 3)
        self.assertFalse(plan["planned_network_needed"])

    def test_revision_scoped_quality_refreshes_pinned_survives(self):
        store = support.fixture("store-versioned.json")
        plan = self.m.build_plan(store, "2026-04-02", roles=["solver"])
        reasons = {entry["entry_id"]: entry["reason"] for entry in plan["refresh"] + plan["reuse"]}
        self.assertEqual(reasons["fictional/orion-c@2026-04-01|-|quality_benchmark.reasoning"], "scope_changed")
        self.assertEqual(reasons["fictional/orion-c@2026-04-01|-|quality_benchmark.long_context"], "pinned_revision")
        self.assertEqual(reasons["fictional/orion-c@2026-04-01|standard-serverless@r1|price.input_per_mtok"], "fresh")

    def test_future_dated_value_is_never_fresh(self):
        store = support.fixture("store-future.json")
        plan = self.m.build_plan(store, "2026-03-20", roles=["planner"])
        entry = [e for e in plan["refresh"] if e["field"] == "quality_benchmark.coding"][0]
        self.assertEqual(entry["reason"], "future_dated")
        offline = self.m.build_plan(store, "2026-03-20", roles=["planner"], offline=True)
        self.assertEqual(offline["hold"][0]["reason"], "future_dated")

    def test_route_revision_change_invalidates_route_scoped_fields_only(self):
        store = support.fixture("store-route-change.json")
        plan = self.m.build_plan(store, "2026-03-20", roles=["router"])
        refreshed = {entry["entry_id"]: entry for entry in plan["refresh"]}
        self.assertIn("fictional/quasar-3@2026-01-20|standard-serverless@r2|price.input_per_mtok", refreshed)
        self.assertIn("fictional/quasar-3@2026-01-20|standard-serverless@r2|latency.ttft_ms", refreshed)
        self.assertEqual(len(plan["reuse"]), 1)
        self.assertEqual(plan["reuse"][0]["field"], "quality_benchmark.coding")

    def test_benchmark_identity_mismatch_is_reported_not_ranked(self):
        store = support.fixture("store-benchmark-mismatch.json")
        plan = self.m.build_plan(store, "2026-03-01", roles=["reviewer"])
        self.assertEqual(plan["comparability"]["quality_benchmark.coding"]["status"], "mismatch")
        self.assertTrue(any("comparability" in warning for warning in plan["warnings"]))
        self.assertEqual(len(plan["reuse"]), 2)

    def test_plan_entries_carry_route_and_scope_information(self):
        plan = self.m.build_plan(support.fixture("store-fresh.json"), "2026-03-10", roles=["planner"])
        for entry in plan["reuse"]:
            self.assertIn("entry_id", entry)
            self.assertIn("route", entry)
            self.assertIn("last_checked", entry)
            self.assertIn("scope", entry)

    def test_plan_is_deterministic(self):
        store = support.fixture("store-fresh.json")
        first = self.m.build_plan(store, "2026-03-10")
        second = self.m.build_plan(store, "2026-03-10")
        self.assertEqual(first, second)
        self.assertEqual(json.dumps(first, sort_keys=True), json.dumps(second, sort_keys=True))

    def test_cli_output_is_byte_identical_across_hash_seeds(self):
        import os
        import subprocess

        command = [
            sys.executable,
            str(support.ROOT / "scripts" / "evidence_store.py"),
            "plan",
            str(support.FIXTURES / "store-benchmark-mismatch.json"),
            "--as-of",
            "2026-03-01",
            "--role",
            "reviewer",
        ]
        outputs = []
        for seed in ("0", "1", "12345"):
            env = dict(os.environ, PYTHONHASHSEED=seed, PYTHONDONTWRITEBYTECODE="1")
            result = subprocess.run(command, capture_output=True, text=True, env=env, cwd=str(support.ROOT))
            self.assertEqual(result.returncode, 0, result.stderr)
            outputs.append(result.stdout)
        self.assertEqual(len(set(outputs)), 1, "plan output varies with PYTHONHASHSEED")


class ValidateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = support.load_helper()

    def test_broken_fixture_is_rejected_with_many_errors(self):
        errors, _ = self.m.validate_store(support.fixture("store-invalid.json"))
        self.assertGreaterEqual(len(errors), 5, errors)

    def test_missing_model_version_is_named(self):
        errors, _ = self.m.validate_store(support.fixture("store-missing-scope.json"))
        self.assertTrue(any("scope.model_version" in error for error in errors), errors)

    def test_secret_shaped_value_is_rejected(self):
        store = support.make_store()
        store["models"][0]["credentials_probe"] = {"api_key": "fictional-placeholder-value"}
        errors, _ = self.m.validate_store(store)
        self.assertTrue(any("credential" in error for error in errors), errors)

    def test_v1_store_requires_explicit_migration(self):
        errors, _ = self.m.validate_store(support.fixture("store-v1-legacy.json"))
        self.assertTrue(any("migrate" in error for error in errors), errors)

    def test_cli_validate_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            good = tmp / "good.json"
            bad = tmp / "bad.json"
            good.write_text(json.dumps(support.fixture("store-fresh.json")), encoding="utf-8")
            bad.write_text(json.dumps(support.fixture("store-invalid.json")), encoding="utf-8")
            self.assertEqual(self.m.main(["validate", str(good)]), 0)
            self.assertEqual(self.m.main(["validate", str(bad)]), 2)

    def test_strict_treats_a_warning_as_failure(self):
        store = support.fixture("store-fresh.json")
        store["example_only"] = True
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "store.json"
            path.write_text(json.dumps(store), encoding="utf-8")
            self.assertEqual(self.m.main(["validate", str(path)]), 0)
            self.assertEqual(self.m.main(["validate", str(path), "--strict"]), 2)


class LedgerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = support.load_helper()

    def test_ledger_is_append_only_and_refuses_duplicate_runs(self):
        plan = self.m.build_plan(support.fixture("store-fresh.json"), "2026-03-10", roles=["planner"])
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "cache-ledger.jsonl"
            entry = self.m.ledger_entry(plan, "run-1")
            self.m.append_ledger(ledger, entry)
            with self.assertRaises(self.m.StoreError):
                self.m.append_ledger(ledger, entry)
            lines = [line for line in ledger.read_text(encoding="utf-8").splitlines() if line.strip()]
            self.assertEqual(len(lines), 1)

    def test_ledger_cli_accepts_a_receipt(self):
        plan = self.m.build_plan(support.fixture("store-fresh.json"), "2026-03-10", roles=["planner"])
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            plan_path = tmp / "plan.json"
            ledger = tmp / "ledger.jsonl"
            receipt_path = tmp / "receipt.json"
            plan_path.write_text(json.dumps(plan), encoding="utf-8")
            receipt_path.write_text(json.dumps({
                "schema": "role-model-collection-receipt/v1",
                "observed_at": "2026-03-10",
                "network_calls": 0,
                "method": "local artifacts only",
                "fields": [],
            }), encoding="utf-8")
            code = self.m.main(["ledger", str(ledger), "--plan", str(plan_path), "--run-id", "run-2", "--receipt", str(receipt_path)])
            self.assertEqual(code, 0)
            written = json.loads(ledger.read_text(encoding="utf-8").splitlines()[0])
            self.assertEqual(written["collection_receipt"]["network_calls"], 0)


class ExampleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = support.load_helper()

    def test_fictional_example_store_validates_and_plans(self):
        store = support.fixture("fictional-store.json") if (support.FIXTURES / "fictional-store.json").is_file() else json.loads(
            (support.ROOT / "examples" / "fictional-store.json").read_text(encoding="utf-8")
        )
        errors, _ = self.m.validate_store(store)
        self.assertEqual(errors, [])
        plan = self.m.build_plan(store, store["example_decision_date"])
        self.assertGreater(plan["summary"]["targets"], 0)
        self.assertIn("planned_network_needed", plan)


if __name__ == "__main__":
    unittest.main()
