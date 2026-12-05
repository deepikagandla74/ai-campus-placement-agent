#!/usr/bin/env python3
"""
Standalone CLI dataset integrity auditor for CI pipelines.

Scans all `data/*.json` files for valid UTF-8 JSON syntax, non-empty collections,
unique `id` fields across scenarios/questions/rules, and required schema keys,
exiting with status code `0` on success or non-zero (`1` / `2`) on violations.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Optional, Sequence

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from utils.dataset_schema_validator import (  # noqa: E402
    DatasetValidationError,
    render_dataset_validation_text,
    validate_all_json_datasets,
)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Validate data/*.json files for UTF-8 JSON syntax, non-empty collections, "
            "unique IDs, and required schema keys."
        )
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path("data"),
        help="Path to the JSON datasets directory (defaults to ./data).",
    )
    parser.add_argument(
        "--allow-empty-dir",
        action="store_true",
        default=False,
        help="Do not fail if the target directory contains zero *.json files.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        default=False,
        help="Emit machine-readable JSON validation output.",
    )

    args = parser.parse_args(argv)
    try:
        report = validate_all_json_datasets(
            data_dir=args.data_dir,
            require_non_empty_dir=not args.allow_empty_dir,
        )
    except DatasetValidationError as exc:
        print(f"Error: {exc.message}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(render_dataset_validation_text(report))

    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())