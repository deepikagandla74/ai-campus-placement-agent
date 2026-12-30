"""Regex practice trainer with real-world pattern presets."""
from __future__ import annotations

import re
from typing import Dict, List


PATTERN_PRESETS: Dict[str, str] = {
    "email": r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$",
    "ipv4": r"^(?:\d{1,3}\.){3}\d{1,3}$",
    "date_iso": r"^\d{4}-\d{2}-\d{2}$",
}


def test_regex_preset(preset_name: str, samples: List[str]) -> Dict[str, object]:
    pattern = PATTERN_PRESETS.get(preset_name.strip().lower())
    if not pattern:
        return {"error": "unknown_preset", "available": sorted(PATTERN_PRESETS)}
    compiled = re.compile(pattern)
    return {
        "preset": preset_name,
        "pattern": pattern,
        "results": [{"value": s, "matched": bool(compiled.match(s))} for s in samples],
    }
