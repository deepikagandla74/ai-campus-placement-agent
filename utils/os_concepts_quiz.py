"""OS concepts quiz bank with concise explanations."""
from __future__ import annotations

from typing import Dict, List


def get_os_quiz_items() -> List[Dict[str, str]]:
    return [
        {
            "topic": "scheduling",
            "question": "Which scheduling algorithm can cause starvation for long jobs?",
            "answer": "Shortest Job First (SJF)",
        },
        {
            "topic": "memory",
            "question": "What occurs when a process spends more time paging than executing?",
            "answer": "Thrashing",
        },
    ]
