"""Placement-cell analytics ROI calculator."""
from __future__ import annotations

from typing import Dict


def compute_placement_roi(
    total_program_cost: float,
    placed_students: int,
    avg_first_year_ctc: float,
) -> Dict[str, float]:
    safe_cost = max(1.0, total_program_cost)
    total_value = max(0, placed_students) * max(0.0, avg_first_year_ctc)
    roi = (total_value - safe_cost) / safe_cost
    return {
        "total_program_cost": round(total_program_cost, 2),
        "total_first_year_value": round(total_value, 2),
        "roi_multiple": round(roi, 2),
        "cost_per_placement": round(safe_cost / max(1, placed_students), 2),
    }
