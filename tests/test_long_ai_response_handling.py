"""
Tests for handling long AI answers in reports and downloads (Issue #1311).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.ai_response_truncator import bound_ai_response


def test_long_ai_response_is_safely_truncated_with_notice():
    huge = "word " * 5000  # 25,000 chars
    res = bound_ai_response(huge, max_chars=1000)
    assert res["was_truncated"] is True
    assert res["original_length"] == len(huge)
    assert len(res["text"]) <= 1020
    assert "truncated" in res["notice"].lower()


def test_normal_ai_response_is_untouched():
    normal = "Short and helpful feedback."
    res = bound_ai_response(normal, max_chars=1000)
    assert res["was_truncated"] is False
    assert res["text"] == normal
    assert res["notice"] is None
