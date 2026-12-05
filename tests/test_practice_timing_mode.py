"""
Tests for untimed practice option (Issue #1307).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.practice_timing_mode import configure_practice_session


def test_untimed_mode_preserves_questions_and_explains_feedback():
    res = configure_practice_session("mock_interview", untimed=True)
    assert res["timing_mode"] == "untimed"
    assert res["time_limit_seconds"] is None
    assert res["questions_identical"] is True
    assert "pace" in res["feedback_note"].lower()
    assert len(res["omitted_metrics"]) >= 1
