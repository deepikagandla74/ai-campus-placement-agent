"""Mock-interview scheduling conflict resolver with timezone-normalized intervals."""
from __future__ import annotations

from datetime import datetime
from typing import Dict, List, Tuple


def intervals_overlap(a: Tuple[datetime, datetime], b: Tuple[datetime, datetime]) -> bool:
    return a[0] < b[1] and b[0] < a[1]


def find_scheduling_conflicts(
    candidate_slot: Tuple[datetime, datetime],
    existing_slots: List[Tuple[str, datetime, datetime]],
) -> Dict[str, object]:
    conflicts = [label for label, start, end in existing_slots if intervals_overlap(candidate_slot, (start, end))]
    return {"has_conflict": len(conflicts) > 0, "conflicts": conflicts}
