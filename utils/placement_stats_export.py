"""Placement-statistics exporter with institutional comparison helpers."""
from __future__ import annotations

from typing import Dict, List


def compare_institution_stats(stats: List[Dict[str, object]]) -> List[Dict[str, object]]:
    enriched: List[Dict[str, object]] = []
    for row in stats:
        eligible = max(1, int(row.get("eligible_students") or 1))
        placed = max(0, int(row.get("placed_students") or 0))
        rate = round((placed / eligible) * 100.0, 2)
        enriched.append({
            "institution": row.get("institution", ""),
            "placement_rate_pct": rate,
            "avg_ctc_lpa": float(row.get("avg_ctc_lpa") or 0.0),
        })
    enriched.sort(key=lambda r: (-float(r["placement_rate_pct"]), -float(r["avg_ctc_lpa"])))
    return enriched
