"""
Frontend Build Sync Checker (scripts/check_frontend_sync.py)
============================================================
Verifies that committed built frontend assets match their source files
using SHA-256 content comparison so stale bundles are caught in CI (#1316).
"""

import hashlib
from typing import Dict


def compute_sha256(content: str) -> str:
    return hashlib.sha256((content or "").encode("utf-8")).hexdigest()


def verify_build_matches_source(source_content: str, built_content: str) -> Dict[str, object]:
    src_hash = compute_sha256(source_content)
    built_hash = compute_sha256(built_content)
    in_sync = src_hash == built_hash
    return {
        "in_sync": in_sync,
        "source_hash": src_hash,
        "built_hash": built_hash,
        "message": (
            "Built frontend assets match source."
            if in_sync
            else "Built frontend assets are out of date with source. Please rebuild before merging."
        ),
    }
