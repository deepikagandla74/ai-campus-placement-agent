"""
Report File Age & Size Retention Cleanup (utils/report_retention_cleanup.py)
============================================================================
Allows administrators to set max age (days) and max total storage (bytes)
for generated report files, with a dry-run preview step before any file is
deleted (#1274).
"""

import os
import time
from typing import Any, Dict, List, Optional, Set


def preview_or_apply_report_cleanup(
    reports_dir: str,
    max_age_days: int = 30,
    max_total_bytes: int = 100 * 1024 * 1024,
    dry_run: bool = True,
    in_use_filenames: Optional[Set[str]] = None,
) -> Dict[str, Any]:
    """
    Identifies generated report files exceeding max_age_days or max_total_bytes.
    When dry_run=True (default), no files are deleted; only the candidate list is returned.
    """
    if not os.path.exists(reports_dir):
        return {
            "success": True,
            "dry_run": dry_run,
            "candidates": [],
            "deleted_count": 0,
            "reclaimed_bytes": 0,
        }

    protected = in_use_filenames or set()
    now = time.time()
    cutoff = now - (max_age_days * 86400)

    files = []
    for name in os.listdir(reports_dir):
        full = os.path.join(reports_dir, name)
        if not os.path.isfile(full):
            continue
        stat = os.stat(full)
        files.append({"name": name, "path": full, "mtime": stat.st_mtime, "size": stat.st_size})

    # Sort oldest first
    files.sort(key=lambda f: f["mtime"])

    candidates: List[Dict[str, Any]] = []
    remaining_bytes = sum(f["size"] for f in files)

    for f in files:
        if f["name"] in protected:
            continue
        too_old = f["mtime"] < cutoff
        over_quota = remaining_bytes > max_total_bytes
        if too_old or over_quota:
            reason = "expired_age" if too_old else "over_size_limit"
            candidates.append({"name": f["name"], "size": f["size"], "reason": reason, "path": f["path"]})
            remaining_bytes -= f["size"]

    deleted_count = 0
    reclaimed_bytes = sum(c["size"] for c in candidates)
    if not dry_run:
        for c in candidates:
            os.remove(c["path"])
            deleted_count += 1

    return {
        "success": True,
        "dry_run": dry_run,
        "candidates": [{"name": c["name"], "size": c["size"], "reason": c["reason"]} for c in candidates],
        "candidate_count": len(candidates),
        "deleted_count": deleted_count,
        "reclaimed_bytes": reclaimed_bytes,
    }
