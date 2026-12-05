"""
Screen-Reader Friendly Interview Timer (utils/a11y_timer.py)
============================================================
Allows students to choose whether to hear timer updates and how often
(e.g., off, every 60s, or 30s), preventing per-second screen-reader
interruptions during practice (#1306).
"""

from typing import Any, Dict

ALLOWED_INTERVALS_SECONDS = {0, 30, 60, 120, 300}


def should_announce_timer(
    remaining_seconds: int,
    announce_enabled: bool = True,
    interval_seconds: int = 60,
) -> Dict[str, Any]:
    """
    Determines whether a timer tick should be announced to a screen reader.
    """
    if not announce_enabled or interval_seconds <= 0:
        return {"announce": False, "message": ""}

    if remaining_seconds <= 0:
        return {"announce": True, "aria_live": "assertive", "message": "Time is up."}

    if remaining_seconds % interval_seconds == 0:
        mins, secs = divmod(remaining_seconds, 60)
        if mins and secs:
            msg = f"{mins} minutes and {secs} seconds remaining."
        elif mins:
            msg = f"{mins} minute{'s' if mins != 1 else ''} remaining."
        else:
            msg = f"{secs} seconds remaining."
        return {"announce": True, "aria_live": "polite", "message": msg}

    return {"announce": False, "message": ""}
