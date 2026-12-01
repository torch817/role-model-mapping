#!/usr/bin/env python3
"""Deterministic cost and success arithmetic for role-model mapping.

Standard library only. Every function states its units and refuses inputs that
would double-count tokens or probabilities.

Usage:
    economics.py cost --workload WORKLOAD.json
    economics.py success --p 0.9 0.95 0.9 --model conditional|independent|bounds

Cost model:
    price_unit says what one listed price covers: per_mtok (1,000,000 tokens),
    per_1k (1,000 tokens) or per_token. Input tokens are split into three
    disjoint categories (uncached, cache_read, cache_write). Output tokens are
    billed completion tokens; reasoning tokens are either already inside that
    count or billed separately -- never both.

Success model:
    A team's acceptance is conditional: P(R1) * P(R2|R1) * P(R3|R1,R2), or an
    independence assumption, or Frechet bounds when neither can be justified.
    There is no unconditional "product of role accuracies" answer.
"""

from __future__ import annotations

import argparse
import json
import math
import sys

PRICE_DENOMINATORS = {"per_mtok": 1_000_000, "per_1k": 1_000, "per_token": 1}
INPUT_CATEGORIES = ("uncached", "cache_read", "cache_write")
REQUIRED_PRICES = {
    "uncached": "input_per_mtok",
    "cache_read": "cache_read_per_mtok",
    "cache_write": "cache_write_per_mtok",
}
REASONING_BILLING = ("included_in_output", "separate")


class EconomicsError(ValueError):
    """Raised for a dimensionally or logically invalid calculation."""


def _non_negative_int(value, where):
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise EconomicsError(f"{where}: expected a non-negative integer token count; got {value!r}")
    return value


def _finite_number(value, where):
    """Coerce a numeric amount to float, refusing anything that is not finite.

    ``nan`` and ``inf`` compare false against every bound, so a ``< 0`` test
    alone lets them through and the CLI emits JSON that no RFC-compliant parser
    accepts. Bools are refused because ``bool`` is an ``int`` subclass.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise EconomicsError(f"{where}: expected a finite number; got {value!r}")
    try:
        number = float(value)
    except OverflowError:
        raise EconomicsError(f"{where}: {value!r} is too large to represent as a finite number") from None
    if not math.isfinite(number):
        raise EconomicsError(f"{where}: expected a finite number; got {value!r}")
    return number


def _finite_result(value, where):
    """Every computed amount must stay finite; overflow is refused, not rounded."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise EconomicsError(f"{where}: the inputs are too large to compute a finite amount; got {value!r}")
    return value


def _unit_power(base, exponent, where):
    """``base ** exponent`` for a probability base and an integer retry cap.

    ``float ** int`` converts the exponent to a double, so a cap beyond that
    range (``10**400``) fails before the arithmetic can underflow to zero. The
    cap is part of the calculation on every path, so it gets the same finite
    check the ``p == 0`` path already applied; a base in [0, 1] then cannot
    overflow, and the ``OverflowError`` guard keeps that guarantee explicit.
    """
    _finite_number(exponent, where)
    try:
        return base ** exponent
    except OverflowError:
        raise EconomicsError(f"{where}: {exponent!r} is too large to represent as a finite number") from None


def _amount(tokens, unit_price, denominator, where):
    """tokens * unit_price / denominator, refusing overflow instead of returning inf."""
    try:
        amount = (float(tokens) * unit_price) / denominator
    except OverflowError:
        raise EconomicsError(f"{where}: token count {tokens!r} is too large to price") from None
    return _finite_result(amount, where)


def _price(prices, key):
    if key not in prices:
        raise EconomicsError(f"prices: missing {key!r} for a token category that is in use")
    value = prices[key]
    price = _finite_number(value, f"prices[{key!r}]")
    if price < 0:
        raise EconomicsError(f"prices[{key!r}]: expected a non-negative number; got {value!r}")
    return price


def compute_cost(
    input_tokens,
    output_tokens,
    prices,
    price_unit="per_mtok",
    reasoning_tokens=0,
    reasoning_billing="included_in_output",
    currency="USD",
):
    """Return the monetary cost of one attempt with an explicit breakdown.

    ``input_tokens`` must be the disjoint split of the prompt: uncached,
    cache_read and cache_write. A combined prompt total is refused, because it
    cannot be priced without knowing the split.
    """
    if price_unit not in PRICE_DENOMINATORS:
        raise EconomicsError(f"price_unit: expected one of {', '.join(PRICE_DENOMINATORS)}; got {price_unit!r}")
    if not isinstance(input_tokens, dict):
        raise EconomicsError("input_tokens: expected an object with uncached, cache_read and cache_write")
    if not isinstance(prices, dict):
        raise EconomicsError(f"prices: expected an object of per-unit prices; got {prices!r}")
    unknown = set(input_tokens) - set(INPUT_CATEGORIES)
    if unknown:
        raise EconomicsError(
            f"input_tokens: unknown categories {sorted(unknown)}; a combined prompt total cannot be priced, "
            "split it into uncached, cache_read and cache_write"
        )
    if reasoning_billing not in REASONING_BILLING:
        raise EconomicsError(f"reasoning_billing: expected one of {', '.join(REASONING_BILLING)}; got {reasoning_billing!r}")
    if isinstance(reasoning_tokens, bool) or not isinstance(reasoning_tokens, int) or reasoning_tokens < 0:
        raise EconomicsError(f"reasoning_tokens: expected a non-negative integer; got {reasoning_tokens!r}")
    if reasoning_billing == "included_in_output" and reasoning_tokens and "reasoning_per_mtok" in prices:
        raise EconomicsError(
            "prices: reasoning_tokens are already inside output_tokens; a separate reasoning price would bill them twice"
        )
    if reasoning_billing == "separate" and not reasoning_tokens:
        raise EconomicsError("reasoning_tokens: separate billing was declared but no reasoning tokens were given")

    denominator = PRICE_DENOMINATORS[price_unit]
    components = {}
    for category in INPUT_CATEGORIES:
        tokens = _non_negative_int(input_tokens.get(category, 0), f"input_tokens.{category}")
        if tokens:
            components["uncached_input" if category == "uncached" else category] = _amount(
                tokens, _price(prices, REQUIRED_PRICES[category]), denominator, f"input_tokens.{category}"
            )

    output = _non_negative_int(output_tokens, "output_tokens")
    if output:
        components["output"] = _amount(output, _price(prices, "output_per_mtok"), denominator, "output_tokens")
    if reasoning_billing == "separate":
        components["reasoning"] = _amount(
            _non_negative_int(reasoning_tokens, "reasoning_tokens"),
            _price(prices, "reasoning_per_mtok"),
            denominator,
            "reasoning_tokens",
        )

    total = _finite_result(sum(components.values()), "total")
    return {
        "currency": currency,
        "price_unit": price_unit,
        "reasoning_billing": reasoning_billing,
        "components": {key: round(value, 10) for key, value in components.items()},
        "total": round(total, 10),
    }


def expected_cost(per_attempt_cost, success_probability, max_attempts):
    """Expected spend when every retry re-sends the full prompt at the same price.

    E[attempts] = sum over k of P(reach attempt k), capped at max_attempts.
    A retry that reuses a cached prefix is cheaper than this; record that as a
    separate scenario instead of silently discounting it here.
    """
    if isinstance(per_attempt_cost, bool) or not isinstance(per_attempt_cost, (int, float)) or per_attempt_cost < 0:
        raise EconomicsError(f"per_attempt_cost: expected a non-negative money amount; got {per_attempt_cost!r}")
    per_attempt_cost = _finite_number(per_attempt_cost, "per_attempt_cost")
    if isinstance(success_probability, bool) or not isinstance(success_probability, (int, float)) or not 0 <= success_probability <= 1:
        raise EconomicsError(f"success_probability: expected a number in [0, 1]; got {success_probability!r}")
    if isinstance(max_attempts, bool) or not isinstance(max_attempts, int) or max_attempts < 1:
        raise EconomicsError(f"max_attempts: expected a positive integer; got {max_attempts!r}")
    if success_probability == 0:
        expected_attempts = _finite_number(max_attempts, "max_attempts")
    else:
        expected_attempts = (
            1 - _unit_power(1 - success_probability, max_attempts, "max_attempts")
        ) / success_probability
    return {
        "expected_attempts": round(_finite_result(expected_attempts, "expected_attempts"), 10),
        "expected_cost": round(_finite_result(per_attempt_cost * expected_attempts, "expected_cost"), 10),
        "assumption": "each retry re-sends the full prompt at the same per-attempt price",
    }


def _check_probabilities(probabilities):
    if not probabilities:
        raise EconomicsError("probabilities: at least one value is required")
    for value in probabilities:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
            raise EconomicsError(f"probabilities: expected values in [0, 1]; got {value!r}")
    return [float(value) for value in probabilities]


def conditional_success(probabilities):
    """P(R1) * P(R2|R1) * P(R3|R1,R2): the caller supplies conditionals."""
    values = _check_probabilities(probabilities)
    product = 1.0
    for value in values:
        product *= value
    return round(product, 10)


def independent_success(probabilities):
    """The product under an explicit independence assumption, not by default."""
    return conditional_success(probabilities)


def frechet_bounds(probabilities):
    """Distribution-free bounds for the probability that every role succeeds."""
    values = _check_probabilities(probabilities)
    lower = max(0.0, sum(values) - (len(values) - 1))
    return {"lower": round(lower, 10), "upper": round(min(values), 10)}


def effective_success(first_attempt_success, attempts):
    """P(at least one accepted attempt) for independent retries of one role."""
    if isinstance(attempts, bool) or not isinstance(attempts, int) or attempts < 0:
        raise EconomicsError(f"attempts: expected a non-negative integer; got {attempts!r}")
    value = _check_probabilities([first_attempt_success])[0]
    if attempts == 0:
        return 0.0
    return round(1 - _unit_power(1 - value, attempts, "attempts"), 10)


def _validate_workload(workload):
    """Check the cost workload envelope before any field is read.

    One file describes one attempt. A JSON array (a batch of tasks) or any other
    non-object is refused here rather than indexed with a string key.
    """
    if not isinstance(workload, dict):
        if isinstance(workload, list):
            got = "a JSON array (a batch of tasks); price one task per file"
        else:
            got = type(workload).__name__
        raise EconomicsError(
            f"workload: expected a JSON object with input_tokens, output_tokens and prices; got {got}"
        )
    missing = [key for key in ("input_tokens", "output_tokens", "prices") if key not in workload]
    if missing:
        raise EconomicsError(f"workload: missing required key(s): {', '.join(missing)}")
    for key in ("input_tokens", "prices"):
        if not isinstance(workload[key], dict):
            raise EconomicsError(f"workload.{key}: expected an object; got {workload[key]!r}")
    return workload


def _cli_cost(args):
    try:
        with open(args.workload, encoding="utf-8") as handle:
            workload = json.loads(handle.read())
    except OSError as exc:
        raise EconomicsError(f"workload: cannot read {args.workload}: {exc.strerror or exc}") from exc
    except json.JSONDecodeError as exc:
        raise EconomicsError(f"workload: {args.workload} is not valid JSON: {exc}") from exc
    workload = _validate_workload(workload)
    cost = compute_cost(
        input_tokens=workload["input_tokens"],
        output_tokens=workload["output_tokens"],
        prices=workload["prices"],
        price_unit=workload.get("price_unit", "per_mtok"),
        reasoning_tokens=workload.get("reasoning_tokens", 0),
        reasoning_billing=workload.get("reasoning_billing", "included_in_output"),
        currency=workload.get("currency", "USD"),
    )
    result = {"per_attempt": cost}
    if "success_probability" in workload:
        result["expected"] = expected_cost(
            cost["total"],
            workload["success_probability"],
            workload.get("max_attempts", 1),
        )
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))
    return 0


def _cli_success(args):
    probabilities = [float(value) for value in args.p]
    if args.model == "conditional":
        value = conditional_success(probabilities)
        result = {"model": "conditional", "assumption": "each value is P(role succeeds | previous roles succeeded)", "success": value}
    elif args.model == "independent":
        value = independent_success(probabilities)
        result = {"model": "independent", "assumption": "role outcomes are independent (state it, never assume it)", "success": value}
    else:
        result = {"model": "bounds", "bounds": frechet_bounds(probabilities)}
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    cost = sub.add_parser("cost", help="price one attempt and, optionally, expected retries")
    cost.add_argument("--workload", required=True, help="workload JSON")
    success = sub.add_parser("success", help="team success under a named probability model")
    success.add_argument("--p", nargs="+", required=True, help="per-role probabilities, in order")
    success.add_argument("--model", choices=("conditional", "independent", "bounds"), default="bounds")
    args = parser.parse_args(argv)
    try:
        if args.command == "cost":
            return _cli_cost(args)
        return _cli_success(args)
    except EconomicsError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
