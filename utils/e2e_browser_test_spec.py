"""End-to-end browser test step specification builder."""
from __future__ import annotations

from typing import Dict, List


def build_e2e_scenario(name: str, base_url: str, steps: List[Dict[str, str]]) -> Dict[str, object]:
    return {
        "name": name.strip(),
        "base_url": base_url.rstrip("/"),
        "step_count": len(steps),
        "steps": list(steps),
    }
