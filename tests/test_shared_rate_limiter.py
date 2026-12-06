"""
Tests for shared rate-limit state across serverless instances (Issue #1039).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.rate_limiter import SharedRateLimiter


def test_shared_rate_limiter_across_instances(tmp_path):
    """Two separate SharedRateLimiter instances must share counters and enforce the same limit."""
    db_file = str(tmp_path / "shared_limits.db")
    instance_a = SharedRateLimiter(db_path=db_file)
    instance_b = SharedRateLimiter(db_path=db_file)

    key = "client_10.0.0.1"
    # 2 requests on instance A
    allowed1, rem1, _ = instance_a.is_allowed(key, max_requests=3, window_seconds=60)
    assert allowed1 is True
    assert rem1 == 2

    allowed2, rem2, _ = instance_a.is_allowed(key, max_requests=3, window_seconds=60)
    assert allowed2 is True
    assert rem2 == 1

    # 3rd request on instance B should see remaining=0
    allowed3, rem3, _ = instance_b.is_allowed(key, max_requests=3, window_seconds=60)
    assert allowed3 is True
    assert rem3 == 0

    # 4th request on instance B must be throttled
    allowed4, rem4, reset_sec = instance_b.is_allowed(key, max_requests=3, window_seconds=60)
    assert allowed4 is False
    assert rem4 == 0
    assert reset_sec >= 1.0


def test_shared_rate_limiter_get_remaining_and_reset(tmp_path):
    """get_remaining and reset should reflect shared state across instances."""
    db_file = str(tmp_path / "shared_limits2.db")
    instance_a = SharedRateLimiter(db_path=db_file)
    instance_b = SharedRateLimiter(db_path=db_file)

    instance_a.is_allowed("user_1", max_requests=5, window_seconds=60)
    rem, max_req, _ = instance_b.get_remaining("user_1", max_requests=5, window_seconds=60)
    assert rem == 4
    assert max_req == 5

    instance_b.reset()
    rem_after, _, _ = instance_a.get_remaining("user_1", max_requests=5, window_seconds=60)
    assert rem_after == 5
