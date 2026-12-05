"""
Screen-Reader Friendly Analysis Progress Helper (utils/a11y_progress.py)
========================================================================
Filters noisy percentage updates so screen-reader live regions only announce
meaningful state transitions: started, completed, or failed (#1302).
"""

from typing import Any, Dict, Optional

MEANINGFUL_STATES = {"started", "completed", "failed", "cancelled"}


def build_aria_announcement(
    status: str,
    previous_status: Optional[str] = None,
    task_label: str = "Resume analysis",
) -> Dict[str, Any]:
    """
    Returns an ARIA live-region announcement payload only when a meaningful
    state transition occurs, avoiding distracting per-percent announcements.
    """
    norm_status = (status or "").strip().lower()
    if norm_status not in MEANINGFUL_STATES or norm_status == (previous_status or "").lower():
        return {"should_announce": False, "aria_live": "off", "message": ""}

    messages = {
        "started": f"{task_label} has started.",
        "completed": f"{task_label} is complete. Results are ready.",
        "failed": f"{task_label} failed. Please review the error message.",
        "cancelled": f"{task_label} was cancelled.",
    }
    politeness = "assertive" if norm_status == "failed" else "polite"
    return {
        "should_announce": True,
        "aria_live": politeness,
        "role": "status" if politeness == "polite" else "alert",
        "message": messages[norm_status],
    }
