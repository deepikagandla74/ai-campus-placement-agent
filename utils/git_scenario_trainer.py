"""Git scenario-based command practice helper."""
from __future__ import annotations

from typing import Dict


SCENARIOS: Dict[str, Dict[str, str]] = {
    "undo_last_commit": {
        "prompt": "Undo the last commit while keeping your changes staged.",
        "solution": "git reset --soft HEAD~1",
    },
    "stash_changes": {
        "prompt": "Temporarily save uncommitted work before switching branches.",
        "solution": "git stash push -m 'wip'",
    },
}


def get_git_scenario(scenario_id: str = "undo_last_commit") -> Dict[str, str]:
    key = scenario_id.strip().lower()
    return {"scenario_id": key, **SCENARIOS.get(key, SCENARIOS["undo_last_commit"])}
