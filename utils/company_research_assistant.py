"""Company-research assistant summarizing culture-fit indicators."""
from __future__ import annotations

from typing import Dict, List


def summarize_company_fit(
    company: str,
    values: List[str],
    user_priorities: List[str],
) -> Dict[str, object]:
    v_set = {v.strip().lower() for v in values if v.strip()}
    p_set = {p.strip().lower() for p in user_priorities if p.strip()}
    overlap = sorted(v_set & p_set)
    score = round((len(overlap) / len(p_set)) * 100.0, 1) if p_set else 0.0
    return {"company": company.strip(), "matched_values": overlap, "fit_score_pct": score}
