"""
Tests for database maintenance mutual-exclusion lock (Issue #1273).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.db_maintenance_lock import MaintenanceLockManager


def test_prevents_concurrent_backup_and_restore():
    mgr = MaintenanceLockManager()

    first = mgr.acquire("backup", owner="admin_1")
    assert first["acquired"] is True

    second = mgr.acquire("restore", owner="admin_2")
    assert second["acquired"] is False
    assert second["active_task"]["task_name"] == "backup"
    assert "already running" in second["message"].lower()

    mgr.release()
    third = mgr.acquire("restore", owner="admin_2")
    assert third["acquired"] is True
