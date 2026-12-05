"""
Untimed Practice Mode Configuration (utils/practice_timing_mode.py)
===================================================================
Provides an untimed option for every timed practice activity with the same
questions/tasks, and clearly explains which feedback metrics depend on timing (#1307).
"""

from typing import Any, Dict


def configure_practice_session(
    activity_type: str,
    untimed: bool = False,
    default_time_limit_seconds: int = 1800,
) -> Dict[str, Any]:
    """
    Configures a practice session as either timed or untimed, returning
    feedback transparency notes when untimed mode is selected.
    """
    if untimed:
        return {
            "success": True,
            "activity_type": activity_type,
            "timing_mode": "untimed",
            "time_limit_seconds": None,
            "questions_identical": True,
            "feedback_note": (
                "Untimed mode active: you will receive full accuracy, structure, and "
                "content feedback. Pace/speed-based scoring is omitted."
            ),
            "omitted_metrics": ["words_per_minute_pace", "time_pressure_bonus"],
        }

    return {
        "success": True,
        "activity_type": activity_type,
        "timing_mode": "timed",
        "time_limit_seconds": default_time_limit_seconds,
        "questions_identical": True,
        "feedback_note": "Timed mode active: accuracy and pacing metrics are both evaluated.",
        "omitted_metrics": [],
    }
