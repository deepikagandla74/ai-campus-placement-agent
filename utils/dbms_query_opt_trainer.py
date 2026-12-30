"""DBMS concepts and query-optimization checklist trainer."""
from __future__ import annotations

from typing import Dict, List


def suggest_query_optimizations(sql: str) -> Dict[str, object]:
    lowered = sql.lower()
    tips: List[str] = []
    if "select *" in lowered:
        tips.append("Select only required columns instead of SELECT *.")
    if "like '%" in lowered:
        tips.append("Leading wildcard LIKE disables standard B-tree index lookups.")
    if "join " in lowered and " on " not in lowered:
        tips.append("Verify JOIN has an explicit ON condition to avoid Cartesian products.")
    return {"optimized": len(tips) == 0, "tips": tips}
