"""Adaptive difficulty adjuster for technical-skill assessments."""
from __future__ import annotations

from typing import Dict


LEVELS = ("easy", "medium", "hard")


def next_assessment_difficulty(current_level: str, correct_streak: int, wrong_streak: int) -> Dict[str, object]:
    lvl = current_level.strip().lower()
    idx = LEVELS.index(lvl) if lvl in LEVELS else 1
    if correct_streak >= 2 and idx < len(LEVELS) - 1:
        idx += 1
    elif wrong_streak >= 2 and idx > 0:
        idx -= 1
    return {"previous": current_level, "next_level": LEVELS[idx]}
