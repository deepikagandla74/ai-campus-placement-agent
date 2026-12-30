"""Coding-profile sync normalizer for LeetCode, Codeforces, and HackerRank."""
from __future__ import annotations

from typing import Dict, List


def normalize_synced_profiles(raw_profiles: List[Dict[str, object]]) -> Dict[str, object]:
    by_platform: Dict[str, Dict[str, object]] = {}
    total_solved = 0
    for p in raw_profiles:
        name = str(p.get("platform") or "").strip().lower()
        if name not in ("leetcode", "codeforces", "hackerrank"):
            continue
        solved = max(0, int(p.get("solved") or 0))
        rating = max(0, int(p.get("rating") or 0))
        by_platform[name] = {"handle": str(p.get("handle") or ""), "solved": solved, "rating": rating}
        total_solved += solved
    return {"platforms": by_platform, "total_solved": total_solved}
