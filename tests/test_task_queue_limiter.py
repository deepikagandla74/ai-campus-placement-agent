"""
Tests for background task queue limit (Issue #1281).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.task_queue_limiter import TaskQueueLimiter


def test_queue_limit_rejects_when_full():
    limiter = TaskQueueLimiter(max_queued_tasks=2)

    assert limiter.try_acquire("t1")["allowed"] is True
    assert limiter.try_acquire("t2")["allowed"] is True

    rejected = limiter.try_acquire("t3")
    assert rejected["allowed"] is False
    assert rejected["status_code"] == 503
    assert "busy" in rejected["message"].lower()

    limiter.release("t1")
    assert limiter.try_acquire("t3")["allowed"] is True
