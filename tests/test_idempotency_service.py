"""
Tests for analysis idempotency keys (Issue #1188).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.idempotency_service import clear_idempotency_store, execute_idempotent_analysis


def test_idempotent_request_replays_original_result():
    clear_idempotency_store()
    calls = {"count": 0}

    def start_analysis():
        calls["count"] += 1
        return {"task_id": f"task_{calls['count']}", "status": "queued"}

    first = execute_idempotent_analysis("key-abc-123", "stu_1", start_analysis)
    assert first["is_replay"] is False
    assert first["result"]["task_id"] == "task_1"

    second = execute_idempotent_analysis("key-abc-123", "stu_1", start_analysis)
    assert second["is_replay"] is True
    assert second["result"]["task_id"] == "task_1"
    assert calls["count"] == 1
