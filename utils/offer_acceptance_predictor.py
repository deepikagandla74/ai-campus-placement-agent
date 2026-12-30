"""Placement-offer acceptance predictor using salary-band comparison."""
from __future__ import annotations

from typing import Dict


def predict_offer_competitiveness(offer_ctc: float, band_low: float, band_high: float) -> Dict[str, object]:
    if band_high <= band_low:
        position = 0.5
    else:
        position = max(0.0, min(1.0, (offer_ctc - band_low) / (band_high - band_low)))
    acceptance_prob = round(0.35 + position * 0.55, 2)
    return {
        "offer_ctc": offer_ctc,
        "band_position": round(position, 2),
        "estimated_acceptance_probability": acceptance_prob,
    }
