"""Collection governance and plan-first chronology regressions (2.1.0).

Every test below is written against the 2.0.0 contract, where a plan carried no
persisted generation time and a receipt's fields outside the refresh list left
only the legacy ``unplanned_collection`` flag false. Against the frozen 2.0.0
baseline these assertions fail; against this tree they must pass.

Run:
    python3 -m unittest discover -s tests -v
    RMM_HELPER=<baseline>/scripts/evidence_store.py python3 -m unittest tests.test_collection_governance -v
"""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import support


PLAN_GENERATED = "2026-03-10T14:00:00Z"


def ledger_for(module, scenario, receipt=None, run_id="run-scenario"):
    plan = module.build_plan(
        scenario["store"],
        scenario["as_of"],
        provenance=scenario.get("provenance"),
    )
    return plan, module.ledger_entry(
        plan, run_id, "fictional scenario", receipt=scenario["receipt"] if receipt is None else receipt
    )


class DeterministicProvenanceTests(unittest.TestCase):
    """A plan may carry provenance only when the caller states it."""

    @classmethod
    def setUpClass(cls):
        cls.m = support.load_helper()

    def test_plan_without_explicit_provenance_is_repeatable_and_wallclock_free(self):
        store = support.make_store()
        first = self.m.build_plan(store, "2026-03-10")
        second = self.m.build_plan(store, "2026-03-10")
        self.assertEqual(first, second, "planning must stay deterministic")
        self.assertIsNone(first.get("provenance"))
        self.assertNotIn("generated_at", json.dumps(first), "no wall-clock value may be injected by default")

    def test_explicit_provenance_is_persisted_in_the_plan(self):
        store = support.make_store()
        plan = self.m.build_plan(
            store,
            "2026-03-10",
            provenance={"generated_at": PLAN_GENERATED, "generated_by": "planner-step"},
        )
        self.assertEqual(plan["provenance"]["generated_at"], PLAN_GENERATED)
        repeat = self.m.build_plan(
            store,
            "2026-03-10",
            provenance={"generated_at": PLAN_GENERATED, "generated_by": "planner-step"},
        )
        self.assertEqual(plan, repeat, "explicit provenance must also be deterministic")

    def test_unknown_provenance_key_is_rejected(self):
        with self.assertRaises(self.m.StoreError):
            self.m.build_plan(
                support.make_store(),
                "2026-03-10",
                provenance={"written_at": PLAN_GENERATED},
            )

    def test_cli_persists_plan_provenance_when_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            store_path = Path(tmp) / "store.json"
            store_path.write_text(json.dumps(support.make_store()), encoding="utf-8")
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                code = self.m.main(
                    [
                        "plan",
                        str(store_path),
                        "--as-of",
                        "2026-03-10",
                        "--generated-at",
                        PLAN_GENERATED,
                        "--generated-by",
                        "planner-step",
                    ]
                )
            self.assertEqual(code, 0, output.getvalue())
            plan = json.loads(output.getvalue())
            self.assertEqual(plan["provenance"]["generated_at"], PLAN_GENERATED)
            self.assertEqual(plan["provenance"]["generated_by"], "planner-step")


class OutsidePlanDetectionTests(unittest.TestCase):
    """Receipt fields outside the refresh list are a violation, planned or not."""

    @classmethod
    def setUpClass(cls):
        cls.m = support.load_helper()

    def test_fields_outside_the_refresh_list_are_named_even_when_network_was_planned(self):
        scenario = support.scenario("scenario-outside-plan.json")
        plan, entry = ledger_for(self.m, scenario)
        self.assertTrue(entry["planned_network_needed"])
        self.assertEqual(
            support.entry_ids(plan["refresh"]),
            scenario["expect"]["refresh_fields"],
        )
        # Documented legacy flag: it only fires when the plan needed no network.
        self.assertFalse(entry["unplanned_collection"], "legacy flag semantics must not change")
        self.assertTrue(entry["unplanned_fields_outside_plan"])
        self.assertEqual(entry["unplanned_fields"], scenario["expect"]["unplanned_fields"])
        self.assertEqual(support.codes(entry["violations"]), ["receipt_fields_outside_plan"])
        self.assertEqual(entry["plan_compliance"], "violated")

    def test_a_receipt_limited_to_the_refresh_list_is_compliant(self):
        scenario = support.scenario("scenario-outside-plan.json")
        receipt = dict(scenario["receipt"])
        receipt["fields"] = [scenario["expect"]["refresh_fields"][0]]
        receipt["network_calls"] = 1
        _, entry = ledger_for(self.m, scenario, receipt=receipt)
        self.assertEqual(entry["violations"], [])
        self.assertEqual(entry["unplanned_fields"], [])
        self.assertFalse(entry["unplanned_fields_outside_plan"])
        self.assertEqual(entry["plan_compliance"], "met")

    def test_calls_without_a_planned_fetch_keep_the_legacy_flag_and_add_a_violation(self):
        scenario = support.scenario("scenario-effort-mismatch.json")
        receipt = {
            "schema": "role-model-collection-receipt/v1",
            "observed_at": "2026-03-10T14:05:00Z",
            "started_at": "2026-03-10T14:04:00Z",
            "network_calls": 1,
            "method": "agent fetched one page the plan did not request",
            "fields": [],
        }
        _, entry = ledger_for(self.m, scenario, receipt=receipt)
        self.assertTrue(entry["unplanned_collection"])
        self.assertIn("unplanned_collection", support.codes(entry["violations"]))
        self.assertEqual(entry["plan_compliance"], "violated")


class ChronologyTests(unittest.TestCase):
    """Plan-first is proven from a persisted plan time and collection start."""

    @classmethod
    def setUpClass(cls):
        cls.m = support.load_helper()

    def test_collection_starting_before_the_plan_is_a_violation(self):
        scenario = support.scenario("scenario-outside-plan.json")
        receipt = dict(scenario["receipt"])
        receipt["started_at"] = "2026-03-10T13:55:00Z"
        receipt["observed_at"] = "2026-03-10T14:09:00Z"
        _, entry = ledger_for(self.m, scenario, receipt=receipt)
        self.assertEqual(entry["plan_chronology"], "collection_straddles_plan")
        self.assertIn("collection_straddles_plan", support.codes(entry["violations"]))
        self.assertEqual(entry["plan_compliance"], "violated")

    def test_collection_ending_before_the_plan_is_a_violation(self):
        scenario = support.scenario("scenario-retroactive-plan.json")
        _, entry = ledger_for(self.m, scenario)
        self.assertEqual(entry["plan_chronology"], scenario["expect"]["chronology"])
        self.assertEqual(support.codes(entry["violations"]), ["collection_before_plan"])

    def test_a_receipt_with_only_its_end_time_cannot_prove_plan_first(self):
        scenario = support.scenario("scenario-retroactive-plan.json")
        unknown = dict(scenario["receipt"])
        unknown.pop("started_at", None)
        unknown["observed_at"] = "2026-03-10T16:10:00Z"
        _, entry = ledger_for(self.m, scenario, receipt=unknown)
        self.assertEqual(entry["plan_chronology"], "unknown")
        self.assertEqual(entry["plan_compliance"], "unknown")
        self.assertIn("collection_start_not_recorded", support.codes(entry["warnings"]))
        self.assertEqual(entry["violations"], [])

    def test_a_date_only_receipt_leaves_chronology_unknown(self):
        scenario = support.scenario("scenario-retroactive-plan.json")
        unknown = dict(scenario["receipt"])
        unknown.pop("started_at", None)
        unknown["observed_at"] = "2026-03-10"
        _, entry = ledger_for(self.m, scenario, receipt=unknown)
        self.assertEqual(entry["plan_chronology"], "unknown")
        self.assertEqual(entry["plan_compliance"], "unknown")
        self.assertIn("chronology_unknown", support.codes(entry["warnings"]))

    def test_missing_plan_provenance_leaves_chronology_unknown(self):
        scenario = support.scenario("scenario-effort-mismatch.json")
        scenario = dict(scenario, provenance=None)
        _, entry = ledger_for(self.m, scenario)
        self.assertEqual(entry["plan_chronology"], "unknown")
        self.assertEqual(entry["plan_compliance"], "unknown")
        self.assertIn("plan_provenance_missing", support.codes(entry["warnings"]))

    def test_missing_receipt_never_proves_quiet_or_compliance(self):
        scenario = support.scenario("scenario-outside-plan.json")
        plan = self.m.build_plan(scenario["store"], scenario["as_of"], provenance=scenario["provenance"])
        self.assertTrue(plan["planned_network_needed"])
        entry = self.m.ledger_entry(plan, "run-no-receipt", "collection not observed")
        self.assertFalse(entry["collection_observed"])
        self.assertIsNone(entry["collection_receipt"])
        self.assertEqual(entry["plan_compliance"], "unknown")
        self.assertIn("collection_not_observed", support.codes(entry["warnings"]))
        self.assertNotIn("collection_quiet", entry)

    def test_started_after_plan_with_matching_fields_is_met(self):
        scenario = support.scenario("scenario-outside-plan.json")
        receipt = dict(scenario["receipt"])
        receipt["fields"] = [scenario["expect"]["refresh_fields"][0]]
        receipt["network_calls"] = 1
        _, entry = ledger_for(self.m, scenario, receipt=receipt)
        self.assertEqual(entry["plan_chronology"], "plan_first")
        self.assertEqual(entry["plan_compliance"], "met")
        self.assertEqual(entry["violations"], [])


class BenchmarkGroupTests(unittest.TestCase):
    """Public effort must split comparability groups; ranks stay inside a group."""

    @classmethod
    def setUpClass(cls):
        cls.m = support.load_helper()

    def test_public_effort_mismatch_splits_the_groups_and_blocks_ranking(self):
        scenario = support.scenario("scenario-effort-mismatch.json")
        plan = self.m.build_plan(scenario["store"], scenario["as_of"], provenance=scenario["provenance"])
        report = plan["comparability"]["quality_benchmark.coding"]
        self.assertEqual(report["status"], "mismatch")
        self.assertEqual(len(report["groups"]), 2)
        self.assertFalse(report["rank_eligible"])
        self.assertIn("settings", report["differences"])
        sizes = sorted(len(group["models"]) for group in report["groups"])
        self.assertEqual(sizes, [1, 1])

    def test_an_unrecorded_component_is_unknown_and_not_rank_eligible(self):
        first = support.quality_field()
        first["benchmark"]["settings"] = "unrecorded"
        second = support.quality_field(model_version="2026-02-01")
        second["benchmark"]["settings"] = "unrecorded"
        store = support.make_store(model_fields={"quality_benchmark.coding": first})
        store["models"].append(
            {
                "model_key": "fictional/atlas-mini@2026-02-01",
                "provider": "fictional",
                "model_id": "atlas-mini",
                "version": "2026-02-01",
                "fields": {"quality_benchmark.coding": second},
                "routes": [],
            }
        )
        store["roles"][0]["candidate_models"].append("fictional/atlas-mini@2026-02-01")
        plan = self.m.build_plan(store, "2026-03-10")
        report = plan["comparability"]["quality_benchmark.coding"]
        self.assertEqual(report["status"], "unknown")
        self.assertFalse(report["rank_eligible"])

    def test_group_output_is_deterministic(self):
        scenario = support.scenario("scenario-effort-mismatch.json")
        first = self.m.build_plan(scenario["store"], scenario["as_of"])
        second = self.m.build_plan(scenario["store"], scenario["as_of"])
        self.assertEqual(first["comparability"], second["comparability"])
        identity_keys = [
            json.dumps(group["identity"], sort_keys=True)
            for group in first["comparability"]["quality_benchmark.coding"]["groups"]
        ]
        self.assertEqual(identity_keys, sorted(identity_keys))


class ScenarioFixtureTests(unittest.TestCase):
    """The three fictional offline fixtures exercise the whole contract."""

    @classmethod
    def setUpClass(cls):
        cls.m = support.load_helper()

    def test_every_scenario_matches_its_recorded_expectation(self):
        self.assertEqual(
            support.scenario_names(),
            [
                "scenario-effort-mismatch.json",
                "scenario-outside-plan.json",
                "scenario-retroactive-plan.json",
            ],
        )
        for name in support.scenario_names():
            with self.subTest(scenario=name):
                scenario = support.scenario(name)
                plan = self.m.build_plan(
                    scenario["store"],
                    scenario["as_of"],
                    provenance=scenario.get("provenance"),
                )
                expect = scenario["expect"]
                self.assertEqual(
                    support.entry_ids(plan["refresh"]),
                    sorted(expect.get("refresh_fields", [])),
                )
                self.assertEqual(
                    support.entry_ids(plan["reuse"]),
                    sorted(expect.get("reuse_fields", [])),
                )
                self.assertEqual(plan["planned_network_needed"], expect["planned_network_needed"])
                for field_id, wanted in expect.get("comparability", {}).items():
                    got = plan["comparability"][field_id]
                    self.assertEqual(got["status"], wanted["status"])
                    self.assertEqual(len(got["groups"]), wanted["groups"])
                    self.assertEqual(got["rank_eligible"], wanted["rank_eligible"])
                entry = self.m.ledger_entry(
                    plan, f"run-{name}", "fictional scenario", receipt=scenario["receipt"]
                )
                self.assertEqual(entry["plan_chronology"], expect["chronology"])
                self.assertEqual(entry["plan_compliance"], expect["plan_compliance"])
                self.assertEqual(support.codes(entry["violations"]), expect["violation_codes"])
                if "unplanned_fields" in expect:
                    self.assertEqual(entry["unplanned_fields"], expect["unplanned_fields"])
                    self.assertEqual(
                        entry["unplanned_fields_outside_plan"],
                        expect["unplanned_fields_outside_plan"],
                    )
                if "unknown_receipt" in expect:
                    unknown = dict(scenario["receipt"])
                    unknown.pop("started_at", None)
                    unknown["observed_at"] = expect["unknown_receipt"]["observed_at"]
                    unknown["fields"] = []
                    unknown["network_calls"] = 0
                    _, unknown_entry = ledger_for(self.m, scenario, receipt=unknown)
                    self.assertEqual(
                        unknown_entry["plan_chronology"],
                        expect["unknown_receipt"]["chronology"],
                    )
                    self.assertEqual(
                        unknown_entry["plan_compliance"],
                        expect["unknown_receipt"]["plan_compliance"],
                    )
                    for code in expect["unknown_receipt"]["warning_codes"]:
                        self.assertIn(code, support.codes(unknown_entry["warnings"]))


if __name__ == "__main__":
    unittest.main()
