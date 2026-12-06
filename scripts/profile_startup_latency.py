#!/usr/bin/env python3
"""
Standalone Blueprint cold-boot, import-time, and memory footprint profiler CLI.

Loads every Blueprint under `blueprints/*.py` in cold isolation via
`importlib.util`, measures import duration, `app.register_blueprint()` overhead,
and `tracemalloc` peak allocation footprint, and outputs a sorted Markdown
bottleneck report (plus optional JSON export).
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Optional, Sequence

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from utils.startup_profiler import (  # noqa: E402
    StartupProfilerError,
    profile_blueprint_cold_boot,
    render_startup_bottleneck_markdown,
)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Profile per-Blueprint import latency (importlib.util), Flask route registration "
            "overhead, and tracemalloc memory footprint, emitting a sorted Markdown report."
        )
    )
    parser.add_argument(
        "--blueprints-dir",
        type=Path,
        default=Path("blueprints"),
        help="Path to the Blueprints directory (defaults to ./blueprints).",
    )
    parser.add_argument(
        "--max-total-boot-ms",
        type=float,
        default=2000.0,
        help="Maximum allowed cumulative cold-boot latency in ms (default: 2000.0).",
    )
    parser.add_argument(
        "--max-single-import-ms",
        type=float,
        default=500.0,
        help="Maximum allowed single Blueprint import time in ms (default: 500.0).",
    )
    parser.add_argument(
        "--out-md",
        type=Path,
        default=None,
        help="Optional output path to write the sorted Markdown bottleneck report.",
    )
    parser.add_argument(
        "--out-json",
        type=Path,
        default=None,
        help="Optional output path to write the JSON profiling report.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        default=False,
        help="Print JSON report to stdout instead of Markdown.",
    )

    args = parser.parse_args(argv)
    try:
        report = profile_blueprint_cold_boot(
            blueprints_dir=args.blueprints_dir,
            max_total_boot_ms=args.max_total_boot_ms,
            max_single_import_ms=args.max_single_import_ms,
        )
    except StartupProfilerError as exc:
        print(f"Error: {exc.message}", file=sys.stderr)
        return 2

    md_report = render_startup_bottleneck_markdown(report)
    json_report = json.dumps(report, indent=2) + "\n"

    if args.out_md is not None:
        args.out_md.parent.mkdir(parents=True, exist_ok=True)
        args.out_md.write_text(md_report, encoding="utf-8")

    if args.out_json is not None:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json_report, encoding="utf-8")

    if args.json:
        print(json_report.strip())
    else:
        print(md_report)

    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())