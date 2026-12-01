"""Tests for the monetary and success-probability arithmetic.

The audit found the cost formula dimensionally ambiguous and the team-success
number an unconditional product. These tests pin the corrected arithmetic.
"""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import support


class CostTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = support.load_economics()

    def test_per_million_price_is_normalised(self):
        cost = self.e.compute_cost(
            input_tokens={"uncached": 1_000_000, "cache_read": 0, "cache_write": 0},
            output_tokens=0,
            prices={"input_per_mtok": 0.9},
        )
        self.assertAlmostEqual(cost["total"], 0.9, places=9)
        cost = self.e.compute_cost(
            input_tokens={"uncached": 500_000, "cache_read": 0, "cache_write": 0},
            output_tokens=0,
            prices={"input_per_mtok": 0.9},
        )
        self.assertAlmostEqual(cost["total"], 0.45, places=9)

    def test_input_categories_are_disjoint_and_additive(self):
        cost = self.e.compute_cost(
            input_tokens={"uncached": 1_000_000, "cache_read": 2_000_000, "cache_write": 500_000},
            output_tokens=1_000_000,
            prices={"input_per_mtok": 1.0, "cache_read_per_mtok": 0.1, "cache_write_per_mtok": 1.25, "output_per_mtok": 2.0},
        )
        self.assertAlmostEqual(cost["components"]["uncached_input"], 1.0, places=9)
        self.assertAlmostEqual(cost["components"]["cache_read"], 0.2, places=9)
        self.assertAlmostEqual(cost["components"]["cache_write"], 0.625, places=9)
        self.assertAlmostEqual(cost["components"]["output"], 2.0, places=9)
        self.assertAlmostEqual(cost["total"], 3.825, places=9)

    def test_a_combined_prompt_total_is_refused(self):
        with self.assertRaises(self.e.EconomicsError):
            self.e.compute_cost(
                input_tokens={"prompt": 1_000_000},
                output_tokens=0,
                prices={"input_per_mtok": 1.0},
            )

    def test_reasoning_already_in_output_may_not_be_priced_twice(self):
        with self.assertRaises(self.e.EconomicsError):
            self.e.compute_cost(
                input_tokens={"uncached": 0, "cache_read": 0, "cache_write": 0},
                output_tokens=1000,
                reasoning_tokens=400,
                reasoning_billing="included_in_output",
                prices={"output_per_mtok": 2.0, "reasoning_per_mtok": 2.0},
            )

    def test_separately_billed_reasoning_is_added_once(self):
        cost = self.e.compute_cost(
            input_tokens={"uncached": 0, "cache_read": 0, "cache_write": 0},
            output_tokens=1_000_000,
            reasoning_tokens=1_000_000,
            reasoning_billing="separate",
            prices={"output_per_mtok": 2.0, "reasoning_per_mtok": 3.0},
        )
        self.assertAlmostEqual(cost["components"]["output"], 2.0, places=9)
        self.assertAlmostEqual(cost["components"]["reasoning"], 3.0, places=9)
        self.assertAlmostEqual(cost["total"], 5.0, places=9)

    def test_unknown_price_unit_is_refused(self):
        with self.assertRaises(self.e.EconomicsError):
            self.e.compute_cost(
                input_tokens={"uncached": 1, "cache_read": 0, "cache_write": 0},
                output_tokens=0,
                prices={"input_per_mtok": 1.0},
                price_unit="per_league",
            )

    def test_missing_price_for_a_used_category_is_refused(self):
        with self.assertRaises(self.e.EconomicsError):
            self.e.compute_cost(
                input_tokens={"uncached": 0, "cache_read": 1000, "cache_write": 0},
                output_tokens=0,
                prices={"input_per_mtok": 1.0},
            )

    def test_retry_cost_counts_every_full_attempt(self):
        result = self.e.expected_cost(per_attempt_cost=1.0, success_probability=0.5, max_attempts=2)
        self.assertAlmostEqual(result["expected_attempts"], 1.5, places=9)
        self.assertAlmostEqual(result["expected_cost"], 1.5, places=9)

    def test_retry_assumption_is_bounded_by_max_attempts(self):
        result = self.e.expected_cost(per_attempt_cost=1.0, success_probability=0.0, max_attempts=3)
        self.assertAlmostEqual(result["expected_cost"], 3.0, places=9)
        with self.assertRaises(self.e.EconomicsError):
            self.e.expected_cost(per_attempt_cost=1.0, success_probability=1.5, max_attempts=3)


class SuccessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = support.load_economics()

    def test_conditional_chain_differs_from_the_independence_product(self):
        ps = [0.9, 0.9, 0.9]
        independent = self.e.independent_success(ps)
        conditional = self.e.conditional_success([0.9, 0.97, 0.95])
        self.assertAlmostEqual(independent, 0.729, places=9)
        self.assertAlmostEqual(conditional, 0.9 * 0.97 * 0.95, places=9)
        self.assertNotAlmostEqual(independent, conditional, places=6)

    def test_fully_correlated_roles_do_not_lose_success(self):
        ps = [0.9, 0.9, 0.9]
        bounds = self.e.frechet_bounds(ps)
        self.assertAlmostEqual(bounds["upper"], 0.9, places=9)
        self.assertAlmostEqual(bounds["lower"], 0.7, places=9)
        self.assertGreaterEqual(bounds["upper"], self.e.independent_success(ps))

    def test_effective_success_with_retries(self):
        self.assertAlmostEqual(self.e.effective_success(0.5, 2), 0.75, places=9)
        self.assertAlmostEqual(self.e.effective_success(0.5, 0), 0.0, places=9)

    def test_probability_out_of_range_is_refused(self):
        with self.assertRaises(self.e.EconomicsError):
            self.e.independent_success([0.9, 1.2])
        with self.assertRaises(self.e.EconomicsError):
            self.e.conditional_success([0.9, -0.1])

    def test_cli_success_reports_a_model_label(self):
        self.assertEqual(self.e.main(["success", "--p", "0.9", "0.9", "0.9", "--model", "bounds"]), 0)

    def test_cli_cost_reads_a_workload(self):
        workload = {
            "price_unit": "per_mtok",
            "prices": {"input_per_mtok": 1.0, "cache_read_per_mtok": 0.1, "output_per_mtok": 2.0},
            "input_tokens": {"uncached": 1000, "cache_read": 9000, "cache_write": 0},
            "output_tokens": 500,
            "success_probability": 0.8,
            "max_attempts": 2,
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "workload.json"
            path.write_text(json.dumps(workload), encoding="utf-8")
            self.assertEqual(self.e.main(["cost", "--workload", str(path)]), 0)


class WorkloadShapeTests(unittest.TestCase):
    """A malformed workload is a typed refusal, never a traceback or exit 1.

    The cost entry point is the same whether one task is priced from a file or a
    whole batch is attempted; both paths must validate the envelope first.
    """

    @classmethod
    def setUpClass(cls):
        cls.e = support.load_economics()

    def run_cost_cli(self, payload=None, text=None, name="workload.json"):
        """Run the cost subcommand on one temp file and return (exit, stderr)."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / name
            if payload is not None:
                path.write_text(json.dumps(payload), encoding="utf-8")
            elif text is not None:
                path.write_text(text, encoding="utf-8")
            err = io.StringIO()
            with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                code = self.e.main(["cost", "--workload", str(path)])
        return code, err.getvalue()

    def assert_refused(self, mention, **kwargs):
        code, message = self.run_cost_cli(**kwargs)
        self.assertEqual(code, 2, message)
        self.assertTrue(message.startswith("error: "), message)
        self.assertIn(mention, message)

    def test_workload_without_input_tokens_is_refused(self):
        self.assert_refused(
            "input_tokens",
            payload={"output_tokens": 10, "prices": {"output_per_mtok": 1.0}},
        )

    def test_workload_without_output_tokens_is_refused(self):
        self.assert_refused(
            "output_tokens",
            payload={"input_tokens": {"uncached": 10}, "prices": {"input_per_mtok": 1.0}},
        )

    def test_workload_without_prices_is_refused(self):
        self.assert_refused(
            "prices",
            payload={"input_tokens": {"uncached": 10}, "output_tokens": 10},
        )

    def test_missing_keys_are_named_together(self):
        code, message = self.run_cost_cli(payload={})
        self.assertEqual(code, 2, message)
        for key in ("input_tokens", "output_tokens", "prices"):
            self.assertIn(key, message)

    def test_batch_shaped_workload_is_refused_not_iterated(self):
        code, message = self.run_cost_cli(
            payload=[
                {"input_tokens": {"uncached": 10}, "output_tokens": 10, "prices": {"input_per_mtok": 1.0}},
                {"input_tokens": {"uncached": 20}, "output_tokens": 10, "prices": {"input_per_mtok": 1.0}},
            ]
        )
        self.assertEqual(code, 2, message)
        self.assertIn("object", message)
        self.assertIn("batch", message)

    def test_non_object_prices_are_refused(self):
        self.assert_refused(
            "prices",
            payload={"input_tokens": {"uncached": 10}, "output_tokens": 10, "prices": [1.0]},
        )

    def test_unreadable_workload_file_is_refused(self):
        code, message = self.run_cost_cli(name="absent-workload.json")
        self.assertEqual(code, 2, message)
        self.assertTrue(message.startswith("error: "), message)
        self.assertIn("workload", message)

    def test_malformed_workload_json_is_refused(self):
        self.assert_refused("JSON", text="{not json")

    def test_compute_cost_refuses_non_object_prices(self):
        with self.assertRaises(self.e.EconomicsError):
            self.e.compute_cost(
                input_tokens={"uncached": 10},
                output_tokens=10,
                prices=[1.0],
            )

    def test_required_fields_alone_still_price_a_task(self):
        """Validation must not demand optional keys or the cache split."""
        code, message = self.run_cost_cli(
            payload={"input_tokens": {"uncached": 1000}, "output_tokens": 500,
                     "prices": {"input_per_mtok": 1.0, "output_per_mtok": 2.0}},
        )
        self.assertEqual(code, 0, message)
        self.assertEqual(message, "")


if __name__ == "__main__":
    unittest.main()
