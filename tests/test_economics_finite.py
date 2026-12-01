"""Regression tests: every money amount must be finite on the way in and out.

Audit finding F2: ``scripts/economics.py`` accepted ``NaN``/``Infinity`` prices
(``nan < 0`` and ``inf < 0`` are both false), and could overflow a finite input
product to ``inf``. Either way the CLI printed ``NaN``/``Infinity`` -- constants
RFC 8259 forbids -- and still exited 0, so a plausible-looking cost was
reported for an unpriceable workload.

These tests pin one invariant: a non-finite or overflowing amount raises the
typed ``EconomicsError``; it is never returned and never serialised.
"""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import support

NAN = float("nan")
INF = float("inf")


def _reject_constants(token):
    """json.loads hook: ``NaN``/``Infinity``/``-Infinity`` are not RFC JSON."""
    raise ValueError(f"non-RFC JSON constant {token!r}")


class FinitePriceInputTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = support.load_economics()

    def _cost(self, prices, tokens=1000, **kwargs):
        return self.e.compute_cost(
            input_tokens={"uncached": tokens, "cache_read": 0, "cache_write": 0},
            output_tokens=0,
            prices=prices,
            **kwargs,
        )

    def test_nan_price_is_refused(self):
        with self.assertRaises(self.e.EconomicsError):
            self._cost({"input_per_mtok": NAN})

    def test_positive_infinity_price_is_refused(self):
        with self.assertRaises(self.e.EconomicsError):
            self._cost({"input_per_mtok": INF})

    def test_negative_infinity_price_is_refused(self):
        with self.assertRaises(self.e.EconomicsError):
            self._cost({"input_per_mtok": -INF})

    def test_non_finite_output_price_is_refused(self):
        with self.assertRaises(self.e.EconomicsError):
            self.e.compute_cost(
                input_tokens={"uncached": 0, "cache_read": 0, "cache_write": 0},
                output_tokens=1000,
                prices={"output_per_mtok": NAN},
            )

    def test_non_finite_reasoning_price_is_refused(self):
        with self.assertRaises(self.e.EconomicsError):
            self.e.compute_cost(
                input_tokens={"uncached": 0, "cache_read": 0, "cache_write": 0},
                output_tokens=0,
                reasoning_tokens=1000,
                reasoning_billing="separate",
                prices={"reasoning_per_mtok": INF},
            )

    def test_boolean_price_is_refused(self):
        with self.assertRaises(self.e.EconomicsError):
            self._cost({"input_per_mtok": True})

    def test_negative_price_is_refused(self):
        with self.assertRaises(self.e.EconomicsError):
            self._cost({"input_per_mtok": -0.5})

    def test_string_price_is_refused(self):
        with self.assertRaises(self.e.EconomicsError):
            self._cost({"input_per_mtok": "0.9"})

    def test_price_too_large_for_a_float_is_refused(self):
        # 10**400 is a valid Python int but overflows float(); it must be a
        # typed EconomicsError, not an OverflowError escaping to the caller.
        with self.assertRaises(self.e.EconomicsError):
            self._cost({"input_per_mtok": 10**400})


class FiniteComputedOutputTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = support.load_economics()

    def test_product_overflow_is_refused(self):
        # finite price x finite token count overflows to inf
        with self.assertRaises(self.e.EconomicsError):
            self.e.compute_cost(
                input_tokens={"uncached": 10, "cache_read": 0, "cache_write": 0},
                output_tokens=0,
                prices={"input_per_mtok": 1e308},
                price_unit="per_token",
            )

    def test_total_overflow_is_refused_when_each_component_is_finite(self):
        with self.assertRaises(self.e.EconomicsError):
            self.e.compute_cost(
                input_tokens={"uncached": 1, "cache_read": 0, "cache_write": 0},
                output_tokens=1,
                prices={"input_per_mtok": 9.9e307, "output_per_mtok": 9.9e307},
                price_unit="per_token",
            )

    def test_token_count_too_large_for_a_float_is_refused(self):
        with self.assertRaises(self.e.EconomicsError):
            self.e.compute_cost(
                input_tokens={"uncached": 10**400, "cache_read": 0, "cache_write": 0},
                output_tokens=0,
                prices={"input_per_mtok": 1.0},
            )

    def test_a_normal_cost_stays_finite_and_rfc_serialisable(self):
        cost = self.e.compute_cost(
            input_tokens={"uncached": 1_000_000, "cache_read": 0, "cache_write": 0},
            output_tokens=0,
            prices={"input_per_mtok": 0.9},
        )
        self.assertAlmostEqual(cost["total"], 0.9, places=9)
        json.dumps(cost, allow_nan=False)


class FiniteExpectedCostTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = support.load_economics()

    def test_nan_per_attempt_cost_is_refused(self):
        with self.assertRaises(self.e.EconomicsError):
            self.e.expected_cost(per_attempt_cost=NAN, success_probability=0.5, max_attempts=2)

    def test_infinite_per_attempt_cost_is_refused(self):
        with self.assertRaises(self.e.EconomicsError):
            self.e.expected_cost(per_attempt_cost=INF, success_probability=0.5, max_attempts=2)

    def test_expected_cost_overflow_is_refused(self):
        with self.assertRaises(self.e.EconomicsError):
            self.e.expected_cost(per_attempt_cost=1e308, success_probability=0.0, max_attempts=2)

    def test_overflowing_retry_cap_is_refused_when_retries_can_happen(self):
        # The p == 0 path already refused an unrepresentable cap; the p > 0
        # path let ``float ** int`` raise a bare OverflowError instead.
        with self.assertRaises(self.e.EconomicsError) as caught:
            self.e.expected_cost(per_attempt_cost=1.0, success_probability=0.5, max_attempts=10**400)
        self.assertIn("max_attempts", str(caught.exception))

    def test_overflowing_retry_cap_is_refused_when_the_first_attempt_succeeds(self):
        with self.assertRaises(self.e.EconomicsError) as caught:
            self.e.expected_cost(per_attempt_cost=1.0, success_probability=1.0, max_attempts=10**400)
        self.assertIn("max_attempts", str(caught.exception))

    def test_effective_success_refuses_an_unrepresentable_retry_cap(self):
        # Same invariant on the other public retry computation.
        with self.assertRaises(self.e.EconomicsError) as caught:
            self.e.effective_success(0.5, 10**400)
        self.assertIn("attempts", str(caught.exception))

    def test_large_but_representable_retry_cap_still_computes(self):
        result = self.e.expected_cost(per_attempt_cost=1.0, success_probability=0.5, max_attempts=10**6)
        self.assertAlmostEqual(result["expected_attempts"], 2.0, places=9)
        self.assertAlmostEqual(result["expected_cost"], 2.0, places=9)
        json.dumps(result, allow_nan=False)

    def test_normal_expected_cost_stays_finite_and_rfc_serialisable(self):
        result = self.e.expected_cost(per_attempt_cost=1.0, success_probability=0.5, max_attempts=2)
        self.assertAlmostEqual(result["expected_cost"], 1.5, places=9)
        json.dumps(result, allow_nan=False)


class FiniteCliTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = support.load_economics()

    def _workload(self, price):
        return {
            "price_unit": "per_mtok",
            "prices": {"input_per_mtok": price},
            "input_tokens": {"uncached": 1_000_000, "cache_read": 0, "cache_write": 0},
            "output_tokens": 0,
            "success_probability": 0.8,
            "max_attempts": 2,
        }

    def _run(self, workload):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "workload.json"
            # json.dumps writes NaN/Infinity literals, which is how such a
            # price reaches the CLI in the first place.
            path.write_text(json.dumps(workload), encoding="utf-8")
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = self.e.main(["cost", "--workload", str(path)])
        return code, out.getvalue(), err.getvalue()

    def test_nan_price_workload_exits_two_with_no_json(self):
        code, out, err = self._run(self._workload(NAN))
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("error:", err)

    def test_infinite_price_workload_exits_two_with_no_json(self):
        code, out, err = self._run(self._workload(INF))
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("error:", err)

    def test_overflowing_retry_cap_workload_exits_two_naming_the_field(self):
        workload = self._workload(0.9)
        workload["max_attempts"] = 10**400
        code, out, err = self._run(workload)
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("max_attempts", err)
        self.assertNotIn("Traceback", err)

    def test_successful_workload_prints_rfc_json(self):
        code, out, _ = self._run(self._workload(0.9))
        self.assertEqual(code, 0)
        json.loads(out, parse_constant=_reject_constants)


if __name__ == "__main__":
    unittest.main()
