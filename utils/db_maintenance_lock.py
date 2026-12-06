"""
Database Maintenance Mutual-Exclusion Lock (utils/db_maintenance_lock.py)
=========================================================================
Ensures only one database maintenance task (backup, restore, or migration)
runs at a time, reporting the active task if a second task is requested (#1273).
"""

import threading
from datetime import datetime, timezone
from typing import Any, Dict, Optional


class MaintenanceLockManager:
    """Thread-safe lock preventing concurrent backup, restore, and update tasks."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active_task: Optional[Dict[str, str]] = None

    def acquire(self, task_name: str, owner: str = "admin") -> Dict[str, Any]:
        with self._lock:
            if self._active_task is not None:
                return {
                    "acquired": False,
                    "active_task": self._active_task,
                    "message": (
                        f"Cannot start '{task_name}': '{self._active_task['task_name']}' "
                        f"is already running (started at {self._active_task['started_at']})."
                    ),
                }
            self._active_task = {
                "task_name": task_name,
                "owner": owner,
                "started_at": datetime.now(timezone.utc).isoformat(),
            }
            return {"acquired": True, "active_task": self._active_task}

    def release(self) -> None:
        with self._lock:
            self._active_task = None

    def status(self) -> Optional[Dict[str, str]]:
        with self._lock:
            return dict(self._active_task) if self._active_task else None


maintenance_lock = MaintenanceLockManager()
