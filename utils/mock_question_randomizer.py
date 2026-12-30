"""Mock-interview question randomizer with progressive difficulty ordering."""
from __future__ import annotations

import random
from typing import Dict, List


DIFFICULTY_ORDER = {"easy": 0, "medium": 1, "hard": 2}


def build_progressive_mock_set(
    bank: List[Dict[str, str]],
    count: int = 5,
    seed: int | None = None,
) -> List[Dict[str, str]]:
    rng = random.Random(seed)
    pool = list(bank)
    rng.shuffle(pool)
    selected = pool[: max(0, count)]
    selected.sort(key=lambda q: DIFFICULTY_ORDER.get(q.get("difficulty", "medium").lower(), 1))
    return selected
