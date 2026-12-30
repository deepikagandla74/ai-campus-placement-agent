"""Placement-offer comparison tool with total-compensation calculator."""
from __future__ import annotations

from typing import Dict, List


def calculate_total_comp(base: float, bonus: float = 0.0, annual_equity: float = 0.0, joining_bonus: float = 0.0) -> Dict[str, float]:
    recurring = base + bonus + annual_equity
    year1 = recurring + joining_bonus
    return {
        "base": round(base, 2),
        "recurring_annual": round(recurring, 2),
        "year_1_total": round(year1, 2),
    }


def rank_offers(offers: List[Dict[str, object]]) -> List[Dict[str, object]]:
    scored = []
    for o in offers:
        tc = calculate_total_comp(
            float(o.get("base") or 0.0),
            float(o.get("bonus") or 0.0),
            float(o.get("annual_equity") or 0.0),
            float(o.get("joining_bonus") or 0.0),
        )
        scored.append({"company": o.get("company", ""), **tc})
    scored.sort(key=lambda r: -float(r["year_1_total"]))
    return scored
