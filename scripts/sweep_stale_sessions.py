#!/usr/bin/env python3
"""
Standalone CLI retention & SQLite maintenance utility.

Purges expired guest-session records (`user-*`) older than a configurable TTL
(default: 90 days) across persistent session-scoped SQLite tables, executes
`PRAGMA optimize`, runs incremental `VACUUM`, and reports reclaimed disk pages.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Optional, Sequence

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from utils.sqlite_retention_sweeper import (  # noqa: E402
    SqliteRetentionSweeperError,
    render_retention_sweep_text,
    sweep_expired_guest_sessions,
)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Purge expired SQLite guest-session records older than --ttl-days, "
            "run PRAGMA optimize, and execute incremental VACUUM."
        )
    )
    parser.add_argument(
        "--db-path",
        type=Path,
        default=None,
        help="Path to the SQLite database file (defaults to Config.DATABASE_PATH).",
    )
    parser.add_argument(
        "--ttl-days",
        type=int,
        default=90,
        help="Retention TTL in days for guest sessions (default: 90).",
    )
    parser.add_argument(
        "--guest-prefix",
        default="user-",
        help="Guest session user_id prefix to target (default: 'user-').",
    )
    parser.add_argument(
        "--incremental-pages",
        type=int,
        default=None,
        help="Optional max pages to free per incremental_vacuum(N) pass (defaults to all freelist pages).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        default=False,
        help="Count expired guest-session rows without deleting or vacuuming.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        default=False,
        help="Output machine-readable JSON maintenance report.",
    )

    args = parser.parse_args(argv)
    try:
        report = sweep_expired_guest_sessions(
            db_path=args.db_path,
            ttl_days=args.ttl_days,
            guest_prefix=args.guest_prefix,
            incremental_pages=args.incremental_pages,
            dry_run=args.dry_run,
        )
    except SqliteRetentionSweeperError as exc:
        if args.json:
            print(json.dumps({"success": False, "message": exc.message}, indent=2))
        else:
            print(f"Error: {exc.message}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps({"success": True, **report}, indent=2))
    else:
        print(render_retention_sweep_text(report))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())