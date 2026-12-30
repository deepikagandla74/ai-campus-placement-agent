"""Campus-drive announcement aggregator with deadline alerts."""
from __future__ import annotations

from datetime import date
from typing import Dict, List


def aggregate_announcements(items: List[Dict[str, object]], today: date | None = None, warn_days: int = 7) -> List[Dict[str, object]]:
    ref = today or date.today()
    alerts: List[Dict[str, object]] = []
    for item in items:
        deadline_str = str(item.get("deadline") or "").strip()
        days_left = None
        if deadline_str:
            days_left = (date.fromisoformat(deadline_str) - ref).days
        alerts.append({
            "company": item.get("company", ""),
            "title": item.get("title", ""),
            "deadline": deadline_str,
            "days_left": days_left,
            "urgent": days_left is not None and 0 <= days_left <= warn_days,
        })
    return alerts
