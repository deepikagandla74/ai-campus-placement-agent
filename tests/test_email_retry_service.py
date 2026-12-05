"""
Tests for controlled email delivery retry service (Issue #1043).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.email_retry_service import (
    PermanentDeliveryError,
    TransientDeliveryError,
    get_delivery_outcomes,
    send_with_retry,
)


def test_transient_failure_retries_and_succeeds():
    calls = {"count": 0}

    def flaky_send(recipient, subject):
        calls["count"] += 1
        if calls["count"] < 3:
            raise TransientDeliveryError("SMTP 421 temporary timeout")

    res = send_with_retry("notif_1043_1", "student@example.com", "Drive Alert", flaky_send, max_attempts=3)
    assert res["success"] is True
    assert res["record"]["status"] == "delivered"
    assert res["record"]["attempts"] == 3

    # Repeat with same notification_id should deduplicate
    dup = send_with_retry("notif_1043_1", "student@example.com", "Drive Alert", flaky_send, max_attempts=3)
    assert dup["deduplicated"] is True
    assert calls["count"] == 3


def test_permanent_failure_not_retried():
    calls = {"count": 0}

    def bad_addr(recipient, subject):
        calls["count"] += 1
        raise PermanentDeliveryError("550 User unknown")

    res = send_with_retry("notif_1043_2", "bad@example.com", "Alert", bad_addr, max_attempts=3)
    assert res["success"] is False
    assert res["record"]["status"] == "permanent_failure"
    assert res["record"]["attempts"] == 1
    assert len(get_delivery_outcomes()) >= 2
