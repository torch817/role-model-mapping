#!/usr/bin/env python3
"""Structural, package, schema, and fixture checks for this skill.

Run from the skill root or anywhere:  python3 scripts/check_skill.py
Exit code 0 means every check passed. No network access is used.
"""

from __future__ import annotations

import importlib.util
import json
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAILURES = []
sys.dont_write_bytecode = True  # keep the skill directory free of __pycache__


def ok(label, detail=""):
    print(f"PASS  {label}" + (f" — {detail}" if detail else ""))


def fail(label, detail):
    FAILURES.append(f"{label}: {detail}")
    print(f"FAIL  {label} — {detail}")


def check(label, condition, detail=""):
    if condition:
        ok(label, detail)
    else:
        fail(label, detail)
    return condition


def load_module(name="evidence_store", filename="evidence_store.py"):
    path = ROOT / "scripts" / filename
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------- structure


def parse_frontmatter(text):
    if not text.startswith("---\n"):
        return None, text
    end = text.find("\n---\n", 4)
    if end == -1:
        return None, text
    raw = text[4:end]
    meta = {}
    for line in raw.splitlines():
        match = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", line)
        if match:
            meta[match.group(1)] = match.group(2).strip().strip('"').strip("'")
    return meta, text[end + 5 :]


def stage_gaps(body):
    """Return stage numbers whose heading or Gate line is missing."""
    gaps = []
    for number in ("1", "2", "3"):
        match = re.search(rf"(?ms)^## Stage {number}\b.*?(?=^## |\Z)", body)
        if not match or "Gate:" not in match.group(0):
            gaps.append(int(number))
    return gaps


def stage_two(text):
    match = re.search(r"(?ms)^## Stage 2\b.*?(?=^## )", text)
    return match.group(0) if match else ""


def structural_checks():
    skill_path = ROOT / "SKILL.md"
    if not check("SKILL.md exists", skill_path.is_file(), str(skill_path)):
        return
    text = skill_path.read_text(encoding="utf-8")
    meta, body = parse_frontmatter(text)
    if not check("frontmatter parses", meta is not None and bool(meta), "missing --- block" if meta is None else ""):
        return

    name = meta.get("name", "")
    check("name matches directory", name == ROOT.name, "" if name == ROOT.name else f"{name!r} vs {ROOT.name!r}")
    check("name format", bool(re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name)), name)
    description = meta.get("description", "")
    check("description <= 60 chars", 0 < len(description) <= 60, f"{len(description)} chars")
    check("description is trigger-first", description.lower().startswith("use when"), description)
    check("description ends with a period", description.endswith("."), description)
    version = meta.get("version", "")
    check("version is semver", bool(re.fullmatch(r"\d+\.\d+\.\d+", version)), version)
    check("license metadata is MIT", meta.get("license") == "MIT", meta.get("license", ""))

    lines = body.splitlines()
    check("body <= 500 lines", len(lines) <= 500, f"{len(lines)} lines")
    for heading in ("## When to Use", "## Gotchas", "## Verification"):
        check(f"section {heading}", heading in body)
    gaps = stage_gaps(body)
    check("three stage headings with gates", not gaps, f"missing stage {gaps}" if gaps else "Stage 1/2/3 present")
    check(
        "stage guard catches a deleted stage",
        stage_gaps("## Stage 1 — a\nGate: x\n\n## Stage 3 — c\nGate: z\n") == [2],
        "guard did not flag a missing Stage 2",
    )

    # plan before fetch: the stage-2 text must validate, then plan, then collect.
    stage = stage_two(text)
    markers = ["evidence_store.py validate", "evidence_store.py plan", "Fetch only the"]
    positions = [stage.find(marker) for marker in markers]
    check(
        "stage 2 orders validate, plan, then collection",
        all(position >= 0 for position in positions) and positions == sorted(positions),
        f"marker positions {positions}",
    )

    # links and referenced paths resolve
    missing = []
    for target in re.findall(r"\]\(([^)]+)\)", body):
        if target.startswith(("http://", "https://", "#", "mailto:")):
            continue
        if not (ROOT / target.split("#")[0]).exists():
            missing.append(target)
    for target in re.findall(r"`((?:references|templates|scripts|evals|examples|tests)/[A-Za-z0-9_./-]+)`", body):
        if not (ROOT / target).exists():
            missing.append(target)
    check("links and file references resolve", not missing, ", ".join(sorted(set(missing))))

    # core stays portable: no host names, machine paths, vendors, or literal prices
    forbidden = {
        "absolute home path": r"/home/",
        "home shorthand": r"~/",
        "host name": r"\bHermes\b",
        "workflow plugin name": r"\bOMH\b",
        "vendor name": r"\b(OpenAI|Anthropic|Google|DeepMind|Meta|Mistral|Alibaba)\b",
        "model family": r"\b(gpt-[0-9]|claude-[0-9a-z]|gemini-[0-9]|llama-[0-9]|qwen[0-9]|deepseek-)",
        "literal price": r"\$\s?\d",
    }
    hits = [label for label, pattern in forbidden.items() if re.search(pattern, body)]
    check("core is host- and vendor-neutral", not hits, ", ".join(hits))


def package_checks():
    skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    meta, _ = parse_frontmatter(skill)
    version = (meta or {}).get("version", "")

    required = [
        "README.md",
        "LICENSE",
        "CHANGELOG.md",
        "scripts/evidence_store.py",
        "scripts/economics.py",
        "evals/cases.json",
        "evals/README.md",
        "examples/fictional-store.json",
        "examples/fictional-report.md",
        "tests/test_audit_regressions.py",
        "tests/test_collection_governance.py",
        "tests/compare_baseline.py",
        "references/deployment-bindings.md",
    ]
    for relative in required:
        check(f"package file {relative}", (ROOT / relative).is_file(), relative)

    license_text = (ROOT / "LICENSE").read_text(encoding="utf-8") if (ROOT / "LICENSE").is_file() else ""
    check("LICENSE is the MIT text", "MIT License" in license_text and "Permission is hereby granted" in license_text)
    check(
        "LICENSE copyright matches metadata author",
        bool(meta.get("author")) and str(meta["author"]) in license_text,
        "copyright holder must match the declared metadata author",
    )
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8") if (ROOT / "CHANGELOG.md").is_file() else ""
    check("CHANGELOG names the current version", f"## [{version}]" in changelog, version)
    readme = (ROOT / "README.md").read_text(encoding="utf-8") if (ROOT / "README.md").is_file() else ""
    check("README states the license", "MIT" in readme)
    check("README shows the test command", "python3 -m unittest discover -s tests" in readme)

    example_store_path = ROOT / "examples" / "fictional-store.json"
    if example_store_path.is_file():
        example = json.loads(example_store_path.read_text(encoding="utf-8"))
        check("example store is marked fictional", example.get("example_only") is True)
        check("example store names its decision date", bool(example.get("example_decision_date")))
    example_report = (ROOT / "examples" / "fictional-report.md").read_text(encoding="utf-8") if (ROOT / "examples" / "fictional-report.md").is_file() else ""
    check("example report is marked fictional", "FICTIONAL" in example_report.upper())
    check("example report separates plan from observed collection", "collection not observed" in example_report.lower())

    # anti-regression text checks for the audited defects
    check("core names the planned-network field", "planned_network_needed" in skill)
    check("core separates plan from collection receipt", "collection receipt" in skill.lower())
    check("core no longer claims the ledger proves no fetch", "proves it fetched nothing" not in skill)
    check("core uses a conditional success chain", "conditional chain" in skill.lower())
    check("core names outside-plan detection", "unplanned_fields_outside_plan" in skill)
    check("core persists an explicit plan time", "--generated-at" in skill)
    check("core reports plan compliance separately", "plan_compliance" in skill)
    check("core requires an eligible set for a superlative", "eligible" in skill.lower())
    check("core refuses invented gates", "Do not invent gates" in skill)

    reuse = (ROOT / "references" / "evidence-reuse.md").read_text(encoding="utf-8")
    check("store doc documents route scope", "scope.route" in reuse)
    check("store doc documents unrecorded identity", "unrecorded" in reuse)
    check("store doc documents the collection receipt", "collection receipt" in reuse.lower())
    check("store doc documents outside-plan detection", "unplanned_fields_outside_plan" in reuse)
    check("store doc documents plan chronology", "plan_chronology" in reuse)

    bindings = (ROOT / "references" / "deployment-bindings.md").read_text(encoding="utf-8")
    check("bindings doc is optional", "optional" in bindings.lower().splitlines()[0].lower() or "This file is optional" in bindings)
    check("bindings doc grants no permission", "grants no permission" in bindings.lower())
    check("bindings doc separates saved from live", "saved" in bindings.lower() and "live" in bindings.lower())

    metrics = (ROOT / "references" / "metrics-and-evidence.md").read_text(encoding="utf-8")
    check("cost doc normalises per million tokens", "/ 1_000_000" in metrics)
    check("cost doc splits cache writes", "cache_write_tokens" in metrics)
    check("cost doc states the disjoint partition", "disjoint" in metrics.lower())
    check("cost doc separates catalog, account and invoice prices", all(word in metrics.lower() for word in ("catalog", "accounting", "invoice")))
    check("cost doc treats cache share as route-bound", "route-bound" in metrics.lower())
    check("cost doc requires a read cutoff and strata", "read cutoff" in metrics.lower() and "strata" in metrics.lower())

    recommendation = (ROOT / "references" / "recommendation.md").read_text(encoding="utf-8")
    check("recommendation documents bounds", "chet" in recommendation and "bounds" in recommendation.lower())
    check(
        "recommendation drops the unconditional product",
        "is multiplicative across roles" not in recommendation,
        "the audited product sentence is back",
    )
    check("recommendation requires an eligible set", "eligible set" in recommendation.lower())
    check("recommendation dates derived citations", "derived or calculated citation" in recommendation.lower())
    check("recommendation refuses invented gates", "Do not invent" in recommendation)

    roles_doc = (ROOT / "references" / "roles.md").read_text(encoding="utf-8")
    planner_row = next((line for line in roles_doc.splitlines() if line.startswith("| Planner / decomposer")), "")
    check("planner row treats cache-read price as relevant", "cache-read price" in planner_row, planner_row)
    check("planner row drops the cache-price irrelevance", "TTFT, cache read price" not in roles_doc)

    report = (ROOT / "templates" / "recommendation-report.md").read_text(encoding="utf-8")
    check("report template documents bounds", "chet" in report and "unconditional" in report.lower())
    check("report template carries the receipt line", "collection not observed" in report.lower())

    # public-safety scan across the shipped tree
    private = {
        "absolute home path": r"/home/[A-Za-z0-9_.-]",
        "windows user path": r"[A-Za-z]:\\\\Users",
        "profile path": r"~/.hermes",
        "credential": r"\b(sk-[A-Za-z0-9]{16}|ghp_[A-Za-z0-9]{20}|AKIA[0-9A-Z]{16})",
        "private key": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
        "email address": r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.(com|org|net|ru|io)\b",
    }
    leaks = []
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file() or ".git" in path.parts or "__pycache__" in path.parts:
            continue
        if path == ROOT / "scripts" / "check_skill.py":
            continue
        if path.suffix not in {".md", ".json", ".py", ".yml", ".yaml", ".txt", ".jsonl"} and path.name not in {"LICENSE"}:
            continue
        content = path.read_text(encoding="utf-8", errors="ignore")
        for label, pattern in private.items():
            if re.search(pattern, content):
                leaks.append(f"{path.relative_to(ROOT)}: {label}")
    check("tree carries no private paths or credentials", not leaks, "; ".join(leaks[:4]))

    # supporting JSON and Python are syntactically valid
    for pattern in ("templates/*.json", "evals/**/*.json", "examples/*.json"):
        for path in sorted(ROOT.glob(pattern)):
            try:
                json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                fail("JSON syntax", f"{path.relative_to(ROOT)}: {exc}")
                return
    ok("JSON syntax", "templates, fixtures, examples parse")

    for pattern in ("scripts/*.py", "tests/*.py"):
        for path in sorted(ROOT.glob(pattern)):
            try:
                compile(path.read_text(encoding="utf-8"), str(path), "exec")
            except SyntaxError as exc:
                fail("Python syntax", f"{path.relative_to(ROOT)}: {exc}")
                return
    ok("Python syntax", "scripts and tests compile")


# ---------------------------------------------------------------- evals


def ids(entries):
    return sorted(item["entry_id"] for item in entries)


def entry(plan, bucket, entry_id):
    return next((item for item in plan[bucket] if item["entry_id"] == entry_id), None)


def run_evals(store_module):
    cases_path = ROOT / "evals" / "cases.json"
    if not check("eval cases exist", cases_path.is_file(), str(cases_path)):
        return
    cases = json.loads(cases_path.read_text(encoding="utf-8"))["cases"]

    invalid_fixtures = {
        ROOT / "evals" / case["fixture"] for case in cases if case["kind"] == "validate-invalid"
    }
    for fixture in sorted((ROOT / "evals").glob("fixtures/*.json")):
        store = json.loads(fixture.read_text(encoding="utf-8"))
        errors, _ = store_module.validate_store(store)
        if fixture in invalid_fixtures:
            check(f"invalid fixture rejected ({fixture.name})", len(errors) >= 1, f"{len(errors)} error(s)")
        else:
            check(f"fixture validates ({fixture.name})", not errors, "; ".join(errors[:2]))

    template = ROOT / "templates" / "model-evidence-record.json"
    if template.is_file():
        errors, _ = store_module.validate_store(json.loads(template.read_text(encoding="utf-8")))
        check("evidence-record template validates", not errors, "; ".join(errors[:2]))
    example = ROOT / "examples" / "fictional-store.json"
    if example.is_file():
        errors, _ = store_module.validate_store(json.loads(example.read_text(encoding="utf-8")))
        check("fictional example store validates", not errors, "; ".join(errors[:2]))

    for case in cases:
        cid = case["id"]
        fixture = ROOT / "evals" / case["fixture"]
        store = json.loads(fixture.read_text(encoding="utf-8"))
        kind = case["kind"]

        if kind == "validate-invalid":
            errors, _ = store_module.validate_store(store)
            check(f"{cid} validator catches broken schema", len(errors) >= case["expect_errors_min"], f"{len(errors)} errors")
            if "expect_error_contains" in case:
                needle = case["expect_error_contains"]
                check(f"{cid} error names the cause", any(needle in error for error in errors), f"no error contains {needle!r}")
            continue

        if kind == "migrate":
            try:
                migrated = store_module.migrate_store(store, case["at"])
            except Exception as exc:  # noqa: BLE001 - a migration failure is a failed case
                fail(f"{cid} migration builds", f"{type(exc).__name__}: {exc}")
                continue
            expect = case["expect"]
            errors, _ = store_module.validate_store(migrated)
            check(f"{cid} migrated store validates", not errors, "; ".join(errors[:2]))
            check(
                f"{cid} routes",
                sum(len(model["routes"]) for model in migrated["models"]) == expect["routes"],
                str(expect["routes"]),
            )
            log = migrated["migrations"][-1]
            check(f"{cid} quarantined", log["quarantined"] == expect["quarantined"], f"got {log['quarantined']}")
            check(f"{cid} records moved", log["records_moved"] == expect["records_moved"], f"got {log['records_moved']}")
            continue

        if kind == "plan-error":
            try:
                store_module.build_plan(
                    store,
                    case["as_of"],
                    roles=case.get("roles"),
                    offline=case.get("offline", False),
                    policy_override=case.get("policy_override"),
                )
            except store_module.StoreError as exc:
                check(f"{cid} is a StoreError", True, "")
                if "expect_error_contains" in case:
                    check(f"{cid} error names the cause", case["expect_error_contains"] in str(exc), str(exc))
            except Exception as exc:  # noqa: BLE001 - record the real failure type
                fail(f"{cid} is a StoreError", f"{type(exc).__name__}: {exc}")
            else:
                fail(f"{cid} is a StoreError", "plan was accepted")
            continue

        try:
            plan = store_module.build_plan(
                store,
                case["as_of"],
                roles=case.get("roles"),
                offline=case.get("offline", False),
                policy_override=case.get("policy_override"),
            )
            again = store_module.build_plan(
                store,
                case["as_of"],
                roles=case.get("roles"),
                offline=case.get("offline", False),
                policy_override=case.get("policy_override"),
            )
        except Exception as exc:  # noqa: BLE001 - report any planning failure as a failed case
            fail(f"{cid} plan builds", f"{type(exc).__name__}: {exc}")
            continue

        expect = case["expect"]
        check(f"{cid} plan is deterministic", plan == again, "" if plan == again else "two runs differ")
        for bucket in ("reuse", "refresh", "hold", "conflicts"):
            want = sorted(expect.get(f"{bucket}_fields", []))
            got = ids(plan[bucket])
            check(f"{cid} {bucket} fields", got == want, f"got {got}; want {want}")
        check(
            f"{cid} planned_network_needed",
            plan["planned_network_needed"] == expect["planned_network_needed"],
            f"got {plan['planned_network_needed']}",
        )
        if "targets" in expect:
            check(f"{cid} target count", plan["summary"]["targets"] == expect["targets"], f"got {plan['summary']['targets']}")
        if "shared_min" in expect:
            check(
                f"{cid} dedupe across roles",
                plan["summary"]["shared_across_roles"] >= expect["shared_min"],
                f"got {plan['summary']['shared_across_roles']}",
            )
        for bucket, key in (("refresh", "refresh_reason"), ("hold", "hold_reason"), ("reuse", "reuse_reason")):
            for entry_id, reason in expect.get(key, {}).items():
                found = entry(plan, bucket, entry_id)
                check(f"{cid} {key} {entry_id}", bool(found) and found["reason"] == reason, f"got {found['reason'] if found else None}")
        if "future_field" in expect and expect.get("refresh_fields"):
            target = entry(plan, "refresh", expect["refresh_fields"][0])
            check(f"{cid} future field", bool(target) and target.get("future_field") == expect["future_field"], str(target and target.get("future_field")))
        for entry_id, parts in expect.get("route_changed", {}).items():
            found = entry(plan, "refresh", entry_id)
            check(f"{cid} route_changed {entry_id}", bool(found) and found.get("route_changed") == parts, str(found and found.get("route_changed")))
        for field_id, status in expect.get("comparability", {}).items():
            got = plan.get("comparability", {}).get(field_id, {})
            check(f"{cid} comparability {field_id}", got.get("status") == status, f"got {got.get('status')}")


def run_ledger_check(store_module):
    store = json.loads((ROOT / "evals" / "fixtures" / "store-fresh.json").read_text(encoding="utf-8"))
    plan = store_module.build_plan(store, "2026-03-10", roles=["planner"])
    ledger_entry = store_module.ledger_entry(plan, "check-run-1", "fixture")
    check("ledger records the plan, not a fetch", ledger_entry["planned_network_needed"] is False and ledger_entry["collection_receipt"] is None)
    check("ledger has no ambiguous network flag", "network" not in ledger_entry)
    with tempfile.TemporaryDirectory() as tmp:
        ledger = Path(tmp) / "cache-ledger.jsonl"
        store_module.append_ledger(ledger, ledger_entry)
        lines = [line for line in ledger.read_text(encoding="utf-8").splitlines() if line.strip()]
        check("ledger append writes one line", len(lines) == 1, f"{len(lines)} line(s)")
        duplicate_rejected = False
        try:
            store_module.append_ledger(ledger, ledger_entry)
        except store_module.StoreError:
            duplicate_rejected = True
        check("ledger refuses a duplicate run id", duplicate_rejected)
    contradiction = {
        "schema": "role-model-collection-receipt/v1",
        "observed_at": "2026-03-10",
        "network_calls": 0,
        "method": "none",
        "fields": ["some-entry"],
    }
    rejected = False
    try:
        store_module.ledger_entry(plan, "check-run-2", receipt=contradiction)
    except store_module.StoreError:
        rejected = True
    check("receipt contradiction is refused", rejected)
    check("default plan carries no invented plan time", plan.get("provenance") is None)
    provenance_plan = store_module.build_plan(
        store, "2026-03-10", roles=["planner"], provenance={"generated_at": "2026-03-10T14:00:00Z"}
    )
    check(
        "plan persists explicit provenance",
        provenance_plan["provenance"]["generated_at"] == "2026-03-10T14:00:00Z",
    )
    outside = {
        "schema": "role-model-collection-receipt/v1",
        "started_at": "2026-03-10T14:05:00Z",
        "observed_at": "2026-03-10T14:09:00Z",
        "network_calls": 1,
        "method": "agent fetched a page the plan did not request",
        "fields": ["not-a-planned-entry"],
    }
    outside_entry = store_module.ledger_entry(provenance_plan, "check-run-3", receipt=outside)
    outside_codes = {item["code"] for item in outside_entry["violations"]}
    check("ledger names a field outside the plan", "receipt_fields_outside_plan" in outside_codes)
    check("ledger withholds compliance for outside-plan collection", outside_entry["plan_compliance"] == "violated")


def run_economics_check():
    try:
        module = load_module("economics", "economics.py")
    except Exception as exc:  # noqa: BLE001
        fail("economics import", f"{type(exc).__name__}: {exc}")
        return
    cost = module.compute_cost(
        input_tokens={"uncached": 1_000_000, "cache_read": 0, "cache_write": 0},
        output_tokens=0,
        prices={"input_per_mtok": 0.9},
    )
    check("economics normalises per million tokens", abs(cost["total"] - 0.9) < 1e-9, str(cost["total"]))
    retry = module.expected_cost(1.0, 0.5, 2)
    check("economics prices retries", abs(retry["expected_cost"] - 1.5) < 1e-9, str(retry["expected_cost"]))
    bounds = module.frechet_bounds([0.9, 0.85, 0.8])
    check("economics reports bounds", bounds["lower"] < bounds["upper"], str(bounds))
    double_billed = False
    try:
        module.compute_cost(
            input_tokens={"uncached": 0, "cache_read": 0, "cache_write": 0},
            output_tokens=1000,
            reasoning_tokens=500,
            reasoning_billing="included_in_output",
            prices={"output_per_mtok": 2.0, "reasoning_per_mtok": 2.0},
        )
    except module.EconomicsError:
        double_billed = True
    check("economics refuses double-billed reasoning", double_billed)


def main():
    print(f"skill root: {ROOT}")
    structural_checks()
    package_checks()
    try:
        module = load_module()
    except Exception as exc:  # noqa: BLE001
        fail("helper import", f"{type(exc).__name__}: {exc}")
    else:
        run_evals(module)
        run_ledger_check(module)
    run_economics_check()

    print()
    if FAILURES:
        print(f"RESULT: FAIL ({len(FAILURES)} check(s))")
        for item in FAILURES:
            print(f"  - {item}")
        return 1
    print("RESULT: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
