"""Clean-code refactoring challenge prompts."""
from __future__ import annotations

from typing import Dict, List


def get_clean_code_challenges() -> List[Dict[str, str]]:
    return [
        {"id": "naming", "goal": "Replace single-letter variables with intent-revealing names."},
        {"id": "long_fn", "goal": "Split a 60-line handler into focused validation, logic, and formatting helpers."},
        {"id": "magic_nums", "goal": "Extract hardcoded numbers into named module constants."},
    ]
