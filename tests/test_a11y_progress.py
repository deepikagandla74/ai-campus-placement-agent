"""
Tests for screen-reader friendly analysis progress announcements (Issue #1302).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.a11y_progress import build_aria_announcement


def test_announces_only_meaningful_transitions():
    start = build_aria_announcement("started", previous_status="queued")
    assert start["should_announce"] is True
    assert start["aria_live"] == "polite"
    assert "started" in start["message"].lower()

    # Granular in_progress updates should not spam screen readers
    tick = build_aria_announcement("in_progress", previous_status="started")
    assert tick["should_announce"] is False

    fail = build_aria_announcement("failed", previous_status="in_progress")
    assert fail["should_announce"] is True
    assert fail["aria_live"] == "assertive"
