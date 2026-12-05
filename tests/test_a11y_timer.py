"""
Tests for screen-reader friendly interview timers (Issue #1306).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.a11y_timer import should_announce_timer


def test_timer_does_not_announce_every_second():
    # 59s remaining with 60s interval -> silent
    tick = should_announce_timer(59, announce_enabled=True, interval_seconds=60)
    assert tick["announce"] is False

    # 60s remaining with 60s interval -> polite announcement
    minute_mark = should_announce_timer(60, announce_enabled=True, interval_seconds=60)
    assert minute_mark["announce"] is True
    assert minute_mark["aria_live"] == "polite"
    assert "1 minute remaining" in minute_mark["message"]


def test_timer_muted_when_disabled():
    res = should_announce_timer(60, announce_enabled=False, interval_seconds=60)
    assert res["announce"] is False
