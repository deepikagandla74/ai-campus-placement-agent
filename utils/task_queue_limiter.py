"""
Background Task Queue Limiter (utils/task_queue_limiter.py)
===========================================================
Enforces a configurable maximum depth for queued background tasks and returns
a clear, user-friendly "busy, try again" message when capacity is reached (#1281).
"""

import os
import threading
from typing import Any, Dict, Optional, Set


class TaskQueueLimiter:
    """Thread-safe bounded queue tracker for background tasks."""

    def __init__(self, max_queued_tasks: Optional[int] = None) -> None:
        self.max_queued_tasks = (
            max_queued_tasks
            if max_queued_tasks is not None
            else int(os.environ.get("MAX_QUEUED_BACKGROUND_TASKS", "20"))
        )
        self._lock = threading.Lock()
        self._active_task_ids: Set[str] = set()

    def try_acquire(self, task_id: str) -> Dict[str, Any]:
        with self._lock:
            if task_id in self._active_task_ids:
                return {"allowed": True, "queued_count": len(self._active_task_ids), "max_queued": self.max_queued_tasks}
            if len(self._active_task_ids) >= self.max_queued_tasks:
                return {
                    "allowed": False,
                    "status_code": 503,
                    "queued_count": len(self._active_task_ids),
                    "max_queued": self.max_queued_tasks,
                    "message": "The analysis service is currently busy, please try again in a few moments.",
                }
            self._active_task_ids.add(task_id)
            return {
                "allowed": True,
                "queued_count": len(self._active_task_ids),
                "max_queued": self.max_queued_tasks,
            }

    def release(self, task_id: str) -> None:
        with self._lock:
            self._active_task_ids.discard(task_id)

    def clear(self) -> None:
        with self._lock:
            self._active_task_ids.clear()


queue_limiter = TaskQueueLimiter()
