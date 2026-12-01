#!/usr/bin/env python3
"""Independent probe: no non-finite amount may enter or leave economics.py.

Complements ``tests/test_economics_finite.py``: it sweeps a matrix of hostile
amounts through the public API and the CLI and accepts exactly two outcomes per
case -- a typed ``EconomicsError``, or a result whose every number is finite and
serialises as RFC 8259 JSON. Anything else (``NaN``/``Infinity`` in the output,
a successful exit for an unpriceable workload, or an untyped ``OverflowError``)
fails the probe.

Usage:
    python3 tests/probe_finite_economics.py
    PROBE_ECON=/path/to/economics.py python3 tests/probe_finite_economics.py

Exit code 0 means every case held. No network access, no writes outside a
temporary directory.
"""

from __future__ import annotations

import importlib.util
import io
import json
import math
import os
import sys
import tempfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ECON = Path(os.environ.get("PROBE_ECON") or Path(__file__).resolve().parents[1] / "scripts" / "economics.py")
spec = importlib.util.spec_from_file_location("econ_probe", ECON)
e = importlib.util.module_from_spec(spec)
spec.loader.exec_module(e)

NAN = float("nan")
INF = float("inf")
NASTY = [NAN, INF, -INF, 1e308, -1e308, 10**400, -(10**400), True, False, None, "0.9", [1], {"x": 1}, 0, 1e-308]
failures = []


def numbers(obj):
    """Every number in a result, ignoring booleans."""
    if isinstance(obj, bool):
        return []
    if isinstance(obj, (int, float)):
        return [obj]
    if isinstance(obj, dict):
        return [n for value in obj.values() for n in numbers(value)]
    if isinstance(obj, (list, tuple)):
        return [n for value in obj for n in numbers(value)]
    return []


def refuse(token):
    raise ValueError(f"non-RFC JSON constant {token!r}")


def check(label, fn):
    try:
        result = fn()
    except e.EconomicsError as exc:
        print(f"OK   {label}: EconomicsError: {exc}")
        return
    except Exception as exc:  # noqa: BLE001 - any other type is a failure
        failures.append(f"{label}: untyped {type(exc).__name__}: {exc}")
        print(f"FAIL {label}: untyped {type(exc).__name__}: {exc}")
        return
    bad = [number for number in numbers(result) if not math.isfinite(number)]
    try:
        json.loads(json.dumps(result, allow_nan=False, sort_keys=True), parse_constant=refuse)
    except Exception as exc:  # noqa: BLE001
        failures.append(f"{label}: non-RFC JSON ({exc})")
        print(f"FAIL {label}: non-RFC JSON ({exc})")
        return
    if bad:
        failures.append(f"{label}: non-finite numbers {bad}")
        print(f"FAIL {label}: non-finite numbers {bad}")
        return
    print(f"OK   {label}: finite result {result.get('total', result)}")


def cli(workload):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "workload.json"
        path.write_text(json.dumps(workload), encoding="utf-8")
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = e.main(["cost", "--workload", str(path)])
    return code, out.getvalue(), err.getvalue()


print("== compute_cost: adversarial prices ==")
for price in NASTY:
    check(f"price={price!r}", lambda price=price: e.compute_cost(
        input_tokens={"uncached": 1000, "cache_read": 0, "cache_write": 0},
        output_tokens=0,
        prices={"input_per_mtok": price},
    ))

print("== compute_cost: adversarial token counts ==")
for tokens in NASTY:
    check(f"tokens={tokens!r}", lambda tokens=tokens: e.compute_cost(
        input_tokens={"uncached": tokens, "cache_read": 0, "cache_write": 0},
        output_tokens=0,
        prices={"input_per_mtok": 1.0},
    ))

print("== compute_cost: finite inputs that overflow ==")
overflow_cases = [
    ("per_token 10 x 1e308", 10, 1e308, "per_token", {}),
    ("per_1k 1e304 x 1e304", 10**304, 1e304, "per_1k", {}),
    ("per_mtok 10**400 x 1", 10**400, 1.0, "per_mtok", {}),
    ("sum of two 9.9e307 components", 1, 9.9e307, "per_token", {"output_tokens": 1, "output_per_mtok": 9.9e307}),
    ("largest finite single component", 1, 1.7e308, "per_token", {}),
    ("subnormal amount", 1, 1e-308, "per_mtok", {}),
]
for label, tokens, price, unit, extra in overflow_cases:
    def run(tokens=tokens, price=price, unit=unit, extra=extra):
        prices = {"input_per_mtok": price}
        if "output_per_mtok" in extra:
            prices["output_per_mtok"] = extra["output_per_mtok"]
        return e.compute_cost(
            input_tokens={"uncached": tokens, "cache_read": 0, "cache_write": 0},
            output_tokens=extra.get("output_tokens", 0),
            prices=prices,
            price_unit=unit,
        )
    check(label, run)

print("== expected_cost ==")
for cost in NASTY:
    check(f"per_attempt_cost={cost!r}", lambda cost=cost: e.expected_cost(cost, 0.5, 2))
for attempts in (10**400, 0, -1, True, 1.5):
    check(f"max_attempts={attempts!r}", lambda attempts=attempts: e.expected_cost(1.0, 0.0, attempts))
check("max_attempts=10**400 with p=0.5", lambda: e.expected_cost(1.0, 0.5, 10**400))
check("effective_success 10**400 attempts", lambda: e.effective_success(0.5, 10**400))
for probability in (NAN, INF, -0.1, 1.1, True, "0.9", 0.0, 1.0):
    check(f"success_probability={probability!r}", lambda p=probability: e.expected_cost(1.0, p, 2))
check("overflow 1e308 x 2 attempts", lambda: e.expected_cost(1e308, 0.0, 2))
check("finite 1e307 x 2 attempts", lambda: e.expected_cost(1e307, 0.0, 2))

print("== CLI ==")


def workload(price, **overrides):
    body = {
        "price_unit": "per_mtok",
        "prices": {"input_per_mtok": price, "output_per_mtok": 2.0},
        "input_tokens": {"uncached": 1000, "cache_read": 0, "cache_write": 0},
        "output_tokens": 10,
        "success_probability": 0.8,
        "max_attempts": 2,
    }
    body.update(overrides)
    return body


for label, body in [("nan price", workload(NAN)), ("inf price", workload(INF)),
                    ("-inf price", workload(-INF)), ("bool price", workload(True))]:
    code, out, err = cli(body)
    if code == 2 and out == "" and "error:" in err:
        print(f"OK   cli {label}: exit=2, no JSON")
    else:
        failures.append(f"cli {label}: exit={code} out={out!r} err={err!r}")
        print(f"FAIL cli {label}: exit={code} out={out!r} err={err!r}")

code, out, err = cli(workload(0.9))
try:
    json.loads(out, parse_constant=refuse) if code == 0 and out else refuse("no output")
    print(f"OK   cli normal: exit={code}, RFC JSON")
except Exception as exc:  # noqa: BLE001
    failures.append(f"cli normal: exit={code} ({exc})")
    print(f"FAIL cli normal: exit={code} ({exc})")

overflow = workload(1e308, price_unit="per_token")
overflow["input_tokens"]["uncached"] = 10
code, out, err = cli(overflow)
if code == 2 and out == "" and "error:" in err:
    print("OK   cli overflow: exit=2, no JSON")
else:
    failures.append(f"cli overflow: exit={code} out={out!r} err={err!r}")
    print(f"FAIL cli overflow: exit={code} out={out!r} err={err!r}")

print()
if failures:
    print(f"PROBE FAILED ({len(failures)}):")
    for failure in failures:
        print("  -", failure)
    sys.exit(1)
print("PROBE PASSED: every amount was finite or refused with EconomicsError")
