#!/usr/bin/env python3
"""
Standalone CLI / CI regression benchmark script for pre-compiled regex rules.

Pre-compiles canonical pattern sets (offer-letter clause scanner rules, GitHub
README readiness rules, and SQL DDL safety rules), enforces input chunk bounds,
and benchmarks worst-case matching latency in microseconds (`us`), returning exit
code `0` when all groups stay within `--max-p95-us` or `1` on budget regression.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from utils.regex_perf_guard import (  # noqa: E402
    CompiledRegexRegistry,
    RegexPerfGuardError,
)

CANONICAL_RULE_GROUPS: Dict[str, List[Dict[str, Any]]] = {
    "offer_clause_rules": [
        {
            "id": "service_bond",
            "pattern": r"\b(?:service\s+agreement|training\s+bond|liquidated\s+damages)\b",
        },
        {
            "id": "notice_period",
            "pattern": r"\bnotice\s+period\s+of\s+\d+\s*(?:days|months)\b",
        },
        {
            "id": "variable_pay",
            "pattern": r"\b(?:variable\s+pay|performance\s+bonus|discretionary\s+incentive)\b",
        },
        {
            "id": "ip_assignment",
            "pattern": r"\b(?:intellectual\s+property|work\s+made\s+for\s+hire|moonlighting)\b",
        },
    ],
    "github_readme_rules": [
        {
            "id": "architecture_heading",
            "pattern": r"^#{2,3}\s+.*(?:architecture|system\s+design|data\s+flow)\b",
        },
        {
            "id": "quickstart_fence",
            "pattern": r"```(?:bash|sh|shell)?[\s\S]{0,1200}?(?:git\s+clone|pip\s+install|pytest)[\s\S]{0,1200}?```",
        },
        {
            "id": "env_example_ref",
            "pattern": r"(?:\.env(?:\.example)?|[A-Z][A-Z0-9_]{2,}=)",
        },
    ],
    "sql_ddl_safety_rules": [
        {
            "id": "forbidden_sql_keywords",
            "pattern": r"\b(?:DROP|ALTER|DELETE|INSERT|UPDATE|REPLACE|TRUNCATE|ATTACH|PRAGMA|SELECT|UNION)\b",
        },
        {
            "id": "create_index_anchor",
            "pattern": r"^CREATE\s+(?:UNIQUE\s+)?INDEX\s+(?:IF\s+NOT\s+EXISTS\s+)?[A-Za-z_][A-Za-z0-9_]*\s+ON\s+[A-Za-z_][A-Za-z0-9_]*\s*\([^;]+\)$",
        },
    ],
}


def run_all_regex_benchmarks(
    iterations: int = 30,
    max_input_chars: int = 40_000,
    max_p95_us: float = 5_000.0,
) -> Dict[str, Any]:
    registry = CompiledRegexRegistry(
        default_max_input_chars=max_input_chars,
        default_budget_us=max_p95_us,
    )

    group_reports: List[Dict[str, Any]] = []
    all_passed = True

    for group_name, rules in CANONICAL_RULE_GROUPS.items():
        registry.register_pattern_set(group_name, rules)
        bench = registry.benchmark_worst_case_latency(
            group_name=group_name,
            iterations=iterations,
            max_input_chars=max_input_chars,
            max_p95_us=max_p95_us,
        )
        group_reports.append(bench)
        if not bench["passed"]:
            all_passed = False

    return {
        "passed": all_passed,
        "iterations": iterations,
        "max_input_chars": max_input_chars,
        "threshold_p95_us": max_p95_us,
        "registry_stats": registry.get_registry_stats(),
        "groups": group_reports,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Benchmark pre-compiled regex rule sets on bounded worst-case payloads "
            "and fail if p95 latency exceeds --max-p95-us."
        )
    )
    parser.add_argument(
        "--iterations",
        type=int,
        default=30,
        help="Number of benchmark iterations per rule (default: 30).",
    )
    parser.add_argument(
        "--max-chars",
        type=int,
        default=40_000,
        help="Input chunk size bound in characters (default: 40000).",
    )
    parser.add_argument(
        "--max-p95-us",
        type=float,
        default=5_000.0,
        help="Maximum allowed p95 latency in microseconds per rule (default: 5000.0 us).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        default=False,
        help="Output machine-readable JSON benchmark report.",
    )

    args = parser.parse_args(argv)
    try:
        report = run_all_regex_benchmarks(
            iterations=args.iterations,
            max_input_chars=args.max_chars,
            max_p95_us=args.max_p95_us,
        )
    except RegexPerfGuardError as exc:
        print(f"Error: {exc.message}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        badge = "PASS" if report["passed"] else "FAIL"
        print(f"=== Compiled Regex Worst-Case Latency Benchmark [{badge}] ===")
        print(
            f"Chunk Bound: {report['max_input_chars']} chars | "
            f"Iterations: {report['iterations']} | "
            f"p95 Budget: {report['threshold_p95_us']} us"
        )
        for grp in report["groups"]:
            print(
                f"  - {grp['group_name']}: max_p95={grp['max_p95_us']} us | "
                f"worst_case={grp['worst_case_us']} us | passed={grp['passed']}"
            )

    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())