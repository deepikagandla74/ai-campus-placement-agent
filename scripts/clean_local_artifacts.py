#!/usr/bin/env python3
"""
Safe, dry-run-by-default workspace maintenance CLI for AI Campus Placement Agent.

Inventories stale SQLite journal sidecars (`*.db-wal`, `*.db-shm`, `*.db-journal`),
cache directories (`__pycache__`, `.pytest_cache`, `.mypy_cache`, `.ruff_cache`),
and temporary generated export artifacts (`*.md`, `*.ics`, `*.csv`, `*.json`),
reporting exact counts and byte-size summaries while requiring `--apply` before
deleting any file or directory.
"""

import argparse
import fnmatch
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

PROTECTED_TOP_DIRS: Tuple[str, ...] = (
    ".git",
    ".venv",
    "venv",
    "env",
    "node_modules",
    ".idea",
    ".vscode",
)

CACHE_DIR_NAMES: Tuple[str, ...] = (
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
)

SQLITE_SIDECAR_PATTERNS: Tuple[str, ...] = (
    "*.db-wal",
    "*.db-shm",
    "*.db-journal",
    "*.sqlite-wal",
    "*.sqlite-shm",
    "*.sqlite-journal",
)

TEMP_EXPORT_PATTERNS: Tuple[str, ...] = (
    "*_Drive_Notice.md",
    "*_Capacity_Estimate.md",
    "offer_letter_clause_audit.md",
    "first_90_days_brag_doc.md",
    "mock_interview_feedback_report.md",
    "weekly_placement_study_plan.md",
    "weekly_placement_study_plan.ics",
    "ctc_salary_breakdown.csv",
    "ctc_salary_breakdown.md",
    "campus_eligibility_report.json",
    "resume_keyword_density_audit.md",
    "campus_interview_experiences.md",
)

CATEGORY_LABELS: Dict[str, str] = {
    "sqlite_sidecars": "SQLite WAL / SHM / Journal Sidecars",
    "cache_dirs": "Python & Test Cache Directories",
    "temp_exports": "Temporary Export Artifacts (.md / .ics / .csv / .json)",
}


def format_byte_size(num_bytes: int) -> str:
    units = ("B", "KB", "MB", "GB")
    size = float(max(0, int(num_bytes)))
    idx = 0
    while size >= 1024.0 and idx < len(units) - 1:
        size /= 1024.0
        idx += 1
    if idx == 0:
        return f"{int(size)} B"
    return f"{size:.2f} {units[idx]}"


def compute_directory_bytes(dir_path: Path) -> Tuple[int, int]:
    total_bytes = 0
    file_count = 0
    for root, _, filenames in os.walk(dir_path):
        for fname in filenames:
            fpath = Path(root) / fname
            try:
                if not fpath.is_symlink():
                    total_bytes += fpath.stat().st_size
                    file_count += 1
            except OSError:
                continue
    return total_bytes, file_count


def _matches_any_pattern(filename: str, patterns: Sequence[str]) -> bool:
    return any(fnmatch.fnmatch(filename, pat) for pat in patterns)


def scan_workspace_artifacts(
    root_dir: Path,
    include_exports: bool = True,
) -> Dict[str, Any]:
    """
    Scans `root_dir` non-destructively and returns an inventory grouped across:
      - `sqlite_sidecars`
      - `cache_dirs`
      - `temp_exports` (when `include_exports=True`)
    """
    base = Path(root_dir).resolve()
    if not base.exists() or not base.is_dir():
        raise ValueError(f"Target workspace directory does not exist: {base}")

    items: List[Dict[str, Any]] = []
    category_totals: Dict[str, Dict[str, Any]] = {
        key: {
            "category": key,
            "label": label,
            "item_count": 0,
            "total_bytes": 0,
            "formatted_size": "0 B",
        }
        for key, label in CATEGORY_LABELS.items()
    }

    for current_root, dirnames, filenames in os.walk(base, topdown=True):
        current_path = Path(current_root)
        rel_root = current_path.relative_to(base)

        # Skip protected virtual environments and VCS directories
        dirnames[:] = [
            d
            for d in dirnames
            if not (rel_root == Path(".") and d in PROTECTED_TOP_DIRS)
            and d not in PROTECTED_TOP_DIRS
        ]

        # Identify cache directories and prune descent into them
        matched_cache_dirs: List[str] = []
        remaining_dirs: List[str] = []
        for d in sorted(dirnames):
            if d in CACHE_DIR_NAMES:
                matched_cache_dirs.append(d)
                dpath = current_path / d
                size_bytes, nested_files = compute_directory_bytes(dpath)
                rel_str = dpath.relative_to(base).as_posix()
                items.append(
                    {
                        "category": "cache_dirs",
                        "kind": "directory",
                        "relative_path": rel_str,
                        "absolute_path": str(dpath),
                        "size_bytes": size_bytes,
                        "formatted_size": format_byte_size(size_bytes),
                        "nested_files": nested_files,
                    }
                )
                category_totals["cache_dirs"]["item_count"] += 1
                category_totals["cache_dirs"]["total_bytes"] += size_bytes
            else:
                remaining_dirs.append(d)

        dirnames[:] = remaining_dirs

        # Identify stale SQLite journal sidecars and temporary exports
        for fname in sorted(filenames):
            fpath = current_path / fname
            if fpath.is_symlink():
                continue

            cat_key: Optional[str] = None
            if _matches_any_pattern(fname, SQLITE_SIDECAR_PATTERNS):
                cat_key = "sqlite_sidecars"
            elif include_exports and _matches_any_pattern(fname, TEMP_EXPORT_PATTERNS):
                cat_key = "temp_exports"

            if cat_key is not None:
                try:
                    size_bytes = fpath.stat().st_size
                except OSError:
                    size_bytes = 0
                rel_str = fpath.relative_to(base).as_posix()
                items.append(
                    {
                        "category": cat_key,
                        "kind": "file",
                        "relative_path": rel_str,
                        "absolute_path": str(fpath),
                        "size_bytes": size_bytes,
                        "formatted_size": format_byte_size(size_bytes),
                        "nested_files": 1,
                    }
                )
                category_totals[cat_key]["item_count"] += 1
                category_totals[cat_key]["total_bytes"] += size_bytes

    for meta in category_totals.values():
        meta["formatted_size"] = format_byte_size(meta["total_bytes"])

    total_items = len(items)
    total_bytes = sum(int(i["size_bytes"]) for i in items)

    return {
        "workspace_root": str(base),
        "total_items": total_items,
        "total_bytes": total_bytes,
        "formatted_total_size": format_byte_size(total_bytes),
        "categories": category_totals,
        "items": items,
    }


def clean_workspace_artifacts(
    root_dir: Path,
    apply: bool = False,
    include_exports: bool = True,
) -> Dict[str, Any]:
    """
    Runs a dry-run inventory by default (`apply=False`). Only removes matched
    SQLite sidecars, cache directories, and temporary export files when `apply=True`.
    """
    inventory = scan_workspace_artifacts(root_dir=root_dir, include_exports=include_exports)
    deleted_count = 0
    reclaimed_bytes = 0
    errors: List[Dict[str, str]] = []

    if apply:
        for entry in inventory["items"]:
            target = Path(entry["absolute_path"])
            try:
                if entry["kind"] == "directory" and target.exists():
                    shutil.rmtree(target)
                    deleted_count += 1
                    reclaimed_bytes += int(entry["size_bytes"])
                elif entry["kind"] == "file" and target.exists():
                    target.unlink()
                    deleted_count += 1
                    reclaimed_bytes += int(entry["size_bytes"])
            except OSError as exc:
                errors.append({"path": entry["relative_path"], "error": str(exc)})

    return {
        **inventory,
        "mode": "APPLY" if apply else "DRY-RUN",
        "applied": bool(apply),
        "deleted_count": deleted_count,
        "reclaimed_bytes": reclaimed_bytes,
        "formatted_reclaimed_size": format_byte_size(reclaimed_bytes),
        "errors": errors,
    }


def render_cleanup_report_text(report: Dict[str, Any]) -> str:
    lines: List[str] = [
        f"=== Workspace Artifact Maintenance [{report['mode']}] ===",
        f"Root Directory : {report['workspace_root']}",
        f"Matched Items  : {report['total_items']} ({report['formatted_total_size']})",
        "",
        "Category Summary:",
    ]
    for cat in report["categories"].values():
        lines.append(
            f"  - {cat['label']}: {cat['item_count']} item(s) | {cat['formatted_size']}"
        )

    if report["items"]:
        lines.extend(["", "Matched Paths:"])
        for item in report["items"]:
            tag = "[DIR ]" if item["kind"] == "directory" else "[FILE]"
            lines.append(
                f"  {tag} {item['relative_path']} ({item['formatted_size']})"
            )

    lines.append("")
    if report["applied"]:
        lines.append(
            f"Deleted {report['deleted_count']} item(s), reclaiming {report['formatted_reclaimed_size']}."
        )
    else:
        lines.append(
            "Dry-run complete. No files or directories were deleted. Re-run with `--apply` to remove."
        )

    return "\n".join(lines)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Dry-run-by-default workspace cleaner for stale SQLite journal sidecars, "
            "Python/pytest cache directories, and temporary generated export artifacts."
        )
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path("."),
        help="Workspace directory to inspect (defaults to current directory).",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        default=False,
        help="Actually delete matched artifacts. Without `--apply`, runs in safe dry-run mode.",
    )
    parser.add_argument(
        "--skip-exports",
        action="store_true",
        default=False,
        help="Keep temporary `.md`/`.ics`/`.csv`/`.json` export artifacts and only scan sidecars & caches.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        default=False,
        help="Output machine-readable JSON summary.",
    )

    args = parser.parse_args(argv)
    try:
        report = clean_workspace_artifacts(
            root_dir=args.root,
            apply=args.apply,
            include_exports=not args.skip_exports,
        )
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(render_cleanup_report_text(report))

    return 1 if report["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())