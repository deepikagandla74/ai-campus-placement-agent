"""
Tests for insufficient information indicators (Issue #1310).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.insufficient_info_guard import evaluate_section_sufficiency


def test_short_inputs_flag_needs_more_info():
    res = evaluate_section_sufficiency("Python developer", "Looking for engineer")
    assert res["has_insufficient_sections"] is True
    assert all(s["status"] == "needs_more_info" for s in res["sections"])


def test_detailed_inputs_mark_sections_supported():
    resume = " ".join(["Python backend engineer with Flask SQL Docker"] * 10)
    jd = " ".join(["Seeking backend engineer skilled in Python SQL Docker"] * 6)
    res = evaluate_section_sufficiency(resume, jd)
    assert res["has_insufficient_sections"] is False
    assert all(s["status"] == "supported" for s in res["sections"])
