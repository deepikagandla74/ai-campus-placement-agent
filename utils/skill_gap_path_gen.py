"""Technical-skill gap analyzer generating prioritized learning-path steps."""
from __future__ import annotations

from typing import Dict, List, Set


def generate_gap_learning_path(required_skills: Set[str], current_skills: Set[str]) -> Dict[str, object]:
    req = {s.strip().lower() for s in required_skills if s.strip()}
    cur = {s.strip().lower() for s in current_skills if s.strip()}
    gaps = sorted(req - cur)
    steps: List[Dict[str, object]] = [
        {"order": idx + 1, "skill": skill, "action": f"Study fundamentals and solve 5 drills on {skill}"}
        for idx, skill in enumerate(gaps)
    ]
    readiness = round((len(req & cur) / len(req)) * 100.0, 1) if req else 100.0
    return {"readiness_pct": readiness, "gaps": gaps, "learning_path": steps}
