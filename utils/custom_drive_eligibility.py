"""Placement-drive eligibility checker supporting custom threshold rules."""
from __future__ import annotations

from typing import Dict, List


def check_custom_eligibility(student: Dict[str, object], rule: Dict[str, object]) -> Dict[str, object]:
    reasons: List[str] = []
    if float(student.get("cgpa") or 0.0) < float(rule.get("min_cgpa") or 0.0):
        reasons.append("min_cgpa_not_met")
    if int(student.get("backlogs") or 0) > int(rule.get("max_backlogs") or 0):
        reasons.append("max_backlogs_exceeded")
    allowed = {str(b).upper() for b in (rule.get("branches") or ())}
    if allowed and str(student.get("branch") or "").upper() not in allowed:
        reasons.append("branch_not_allowed")
    return {"eligible": len(reasons) == 0, "reasons": reasons}
