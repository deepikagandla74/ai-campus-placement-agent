#!/usr/bin/env python3
"""
Standalone `concurrent.futures.ThreadPoolExecutor` load-testing CLI.

Simulates concurrent user sessions across key GET and POST routes, computes
throughput (RPS), p50/p95/p99 latencies, and error rates, writes Markdown and
JSON reports when requested, and returns exit code `0` on SLO pass or `1` on
threshold breach.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Optional, Sequence

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from utils.load_benchmark_engine import (  # noqa: E402
    LoadBenchmarkError,
    render_load_benchmark_markdown,
    run_concurrent_load_benchmark,
)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Run a concurrent ThreadPoolExecutor load benchmark across key GET/POST routes "
            "and emit Markdown + JSON latency and error-rate reports."
        )
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=12,
        help="Number of concurrent simulated user sessions (default: 12).",
    )
    parser.add_argument(
        "--requests-per-worker",
        type=int,
        default=20,
        help="Number of sequential GET/POST requests per worker session (default: 20).",
    )
    parser.add_argument(
        "--max-error-rate",
        type=float,
        default=1.0,
        help="Maximum allowed error rate percentage before failing CI (default: 1.0).",
    )
    parser.add_argument(
        "--max-p95-ms",
        type=float,
        default=250.0,
        help="Maximum allowed aggregate p95 latency in milliseconds (default: 250.0).",
    )
    parser.add_argument(
        "--out-md",
        type=Path,
        default=None,
        help="Optional output path to write the Markdown benchmark report.",
    )
    parser.add_argument(
        "--out-json",
        type=Path,
        default=None,
        help="Optional output path to write the JSON benchmark report.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        default=False,
        help="Print JSON report to stdout instead of Markdown.",
    )

    args = parser.parse_args(argv)
    try:
        report = run_concurrent_load_benchmark(
            workers=args.workers,
            requests_per_worker=args.requests_per_worker,
            max_error_rate_pct=args.max_error_rate,
            max_p95_ms=args.max_p95_ms,
        )
    except LoadBenchmarkError as exc:
        print(f"Error: {exc.message}", file=sys.stderr)
        return 2

    md_text = render_load_benchmark_markdown(report)
    json_text = json.dumps(report, indent=2) + "\n"

    if args.out_md is not None:
        args.out_md.parent.mkdir(parents=True, exist_ok=True)
        args.out_md.write_text(md_text, encoding="utf-8")

    if args.out_json is not None:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json_text, encoding="utf-8")

    if args.json:
        print(json_text.strip())
    else:
        print(md_text)

    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())