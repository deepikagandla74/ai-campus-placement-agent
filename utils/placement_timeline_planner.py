"""Placement-timeline planner with milestone tracking relative to drive date."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Dict, List


def build_placement_timeline(drive_date: date) -> List[Dict[str, object]]:
    plan = (
        (-28, "Finalize resume and get peer review"),
        (-21, "Complete DSA core patterns revision"),
        (-14, "Run 2 timed mock technical interviews"),
        (-7, "Research company products, role, and culture"),
        (-2, "Prepare STAR behavioral stories and questions"),
        (0, "Placement drive day"),
    )
    return [
        {"offset_days": off, "date": (drive_date + timedelta(days=off)).isoformat(), "milestone": text}
        for off, text in plan
    ]
