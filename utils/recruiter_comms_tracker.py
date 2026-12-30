"""Recruiter-communication tracker with response-time analytics."""
from __future__ import annotations

from typing import Dict, List


def analyze_response_times(threads: List[Dict[str, float]]) -> Dict[str, object]:
    hours = [max(0.0, float(t.get("response_hours") or 0.0)) for t in threads if "response_hours" in t]
    if not hours:
        return {"count": 0, "avg_hours": 0.0, "max_hours": 0.0}
    return {
        "count": len(hours),
        "avg_hours": round(sum(hours) / len(hours), 2),
        "max_hours": round(max(hours), 2),
    }
