"""
Transactional Maintenance Runner (utils/transactional_maintenance.py)
=====================================================================
Executes multi-step database maintenance commands inside a single transaction
so any failure rolls back all partial changes and reports the exact failed
step (#1278).
"""

import sqlite3
from typing import Any, Callable, Dict, List, Tuple


def run_transactional_maintenance(
    conn: sqlite3.Connection,
    steps: List[Tuple[str, Callable[[sqlite3.Connection], None]]],
) -> Dict[str, Any]:
    """
    Runs each `(step_name, step_fn)` inside a single SQLite transaction.
    Rolls back on any exception and reports which step failed.
    """
    completed_steps: List[str] = []
    try:
        conn.execute("BEGIN")
        for step_name, step_fn in steps:
            try:
                step_fn(conn)
                completed_steps.append(step_name)
            except Exception as exc:
                conn.rollback()
                return {
                    "success": False,
                    "rolled_back": True,
                    "failed_step": step_name,
                    "completed_before_failure": completed_steps,
                    "error": str(exc),
                }
        conn.commit()
        return {
            "success": True,
            "rolled_back": False,
            "completed_steps": completed_steps,
        }
    except Exception as exc:
        try:
            conn.rollback()
        except Exception:
            pass
        return {
            "success": False,
            "rolled_back": True,
            "failed_step": "transaction_control",
            "error": str(exc),
        }
