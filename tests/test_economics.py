"""Tests for the monetary and success-probability arithmetic.

The audit found the cost formula dimensionally ambiguous and the team-success
number an unconditional product. These tests pin the corrected arithmetic.
"""

from __future__ import annotations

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


if __name__ == "__main__":
    unittest.main()
