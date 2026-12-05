"""
Persistent Cross-Page Task Status Region (utils/persistent_task_status.py)
==========================================================================
Maintains a keyboard-accessible summary of running, completed, or failed
background tasks so students can inspect status after navigating to another
page without relying on color alone or transient toasts (#1304).
"""

from typing import Any, Dict, List

_STUDENT_TASK_STATUS: Dict[str, List[Dict[str, Any]]] = {}

STATUS_LABELS = {
    "queued": "Queued",
    "running": "Running",
    "completed": "Completed",
    "failed": "Failed",
}


def upsert_persistent_task_status(
    student_id: str,
    task_id: str,
    title: str,
    status: str,
    result_url: str = "",
) -> Dict[str, Any]:
    norm_status = (status or "queued").lower()
    label = STATUS_LABELS.get(norm_status, norm_status.title())
    items = _STUDENT_TASK_STATUS.setdefault(student_id, [])
    for item in items:
        if item["task_id"] == task_id:
            item.update({"status": norm_status, "status_text": label, "result_url": result_url})
            return {"success": True, "task": item}

    record = {
        "task_id": task_id,
        "title": title,
        "status": norm_status,
        "status_text": label,
        "result_url": result_url,
        "keyboard_focusable": True,
    }
    items.append(record)
    return {"success": True, "task": record}


def get_persistent_task_status_list(student_id: str) -> Dict[str, Any]:
    return {
        "success": True,
        "student_id": student_id,
        "tasks": list(_STUDENT_TASK_STATUS.get(student_id, [])),
    }
