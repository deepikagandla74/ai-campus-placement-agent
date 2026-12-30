"""Resume-ATS keyword match simulator and optimization tips."""
from __future__ import annotations

import re
from typing import Dict, List, Set


def simulate_ats_score(resume_text: str, jd_keywords: Set[str]) -> Dict[str, object]:
    tokens = set(re.findall(r"[a-z0-9+#.]+", resume_text.lower()))
    targets = {k.strip().lower() for k in jd_keywords if k.strip()}
    if not targets:
        return {"score_pct": 100.0, "matched": [], "missing": []}
    matched = sorted(targets & tokens)
    missing = sorted(targets - tokens)
    score = round((len(matched) / len(targets)) * 100.0, 1)
    return {"score_pct": score, "matched": matched, "missing": missing}
