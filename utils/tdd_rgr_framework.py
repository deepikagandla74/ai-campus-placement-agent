"""Test-driven development (TDD) red-green-refactor workflow tracker."""
from __future__ import annotations

from typing import Dict


def next_tdd_phase(current: str) -> Dict[str, str]:
    order = {"red": "green", "green": "refactor", "refactor": "red"}
    key = current.strip().lower()
    nxt = order.get(key, "red")
    hints = {
        "red": "Write a minimal failing test first.",
        "green": "Write just enough code to make the test pass.",
        "refactor": "Clean up duplication while keeping all tests green.",
    }
    return {"current": key, "next": nxt, "hint": hints[nxt]}
