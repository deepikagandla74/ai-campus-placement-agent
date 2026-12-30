"""Salary-negotiation simulator with counter-offer scenario calculation."""
from __future__ import annotations

from typing import Dict


def simulate_counter_offer(initial_offer: float, desired_bump_pct: float = 12.0) -> Dict[str, object]:
    bump = max(0.0, min(50.0, desired_bump_pct))
    counter = round(initial_offer * (1.0 + bump / 100.0), 2)
    midpoint = round((initial_offer + counter) / 2.0, 2)
    return {
        "initial_offer": round(initial_offer, 2),
        "counter_offer": counter,
        "likely_settlement": midpoint,
    }
