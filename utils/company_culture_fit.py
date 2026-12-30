"""Company-culture fit assessment aggregating review dimension scores."""
from __future__ import annotations

from typing import Dict


def score_culture_fit(
    ratings: Dict[str, float],
    weights: Dict[str, float] | None = None,
) -> Dict[str, object]:
    if not ratings:
        return {"overall_fit": 0.0, "dimensions": {}}
    w = weights or {k: 1.0 for k in ratings}
    total_w = sum(max(0.0, w.get(k, 1.0)) for k in ratings)
    if total_w <= 0:
        return {"overall_fit": 0.0, "dimensions": dict(ratings)}
    weighted = sum(ratings[k] * max(0.0, w.get(k, 1.0)) for k in ratings) / total_w
    return {"overall_fit": round(weighted, 2), "dimensions": dict(ratings)}
