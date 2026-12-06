#!/usr/bin/env python3
"""
Standalone CI & CLI schema and query-plan gate for persistent SQLite tables.

Provisions an ephemeral `:memory:` SQLite database with all persistent table
schemas and indexes, runs `EXPLAIN QUERY PLAN` on every registered production
query, and returns exit code `0` on clean indexed execution plans or `1` if any
query triggers a full table `SCAN` or `USE TEMP B-TREE`.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Optional, Sequence

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from utils.sqlite_plan_auditor import (  # noqa: E402
    SqlitePlanAuditorError,
    audit_persistent_sqlite_query_plans,
    render_sqlite_plan_audit_text,
)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Inspect every persistent SQLite table's production queries via EXPLAIN QUERY PLAN "
            "and fail CI if any query triggers a full SCAN or USE TEMP B-TREE."
        )
    )
    parser.add_argument(
        "--allow-temp-btree",
        action="store_true",
        default=False,
        help="Allow USE TEMP B-TREE steps while still failing on full table SCANs.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        default=False,
        help="Emit machine-readable JSON audit output.",
    )

    args = parser.parse_args(argv)
    try:
        report = audit_persistent_sqlite_query_plans(
            forbid_temp_btree=not args.allow_temp_btree,
        )
    except SqlitePlanAuditorError as exc:
        if args.json:
            print(json.dumps({"success": False, "message": exc.message}, indent=2))
        else:
            print(f"Error: {exc.message}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(render_sqlite_plan_audit_text(report))

    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())