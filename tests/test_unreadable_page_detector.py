"""
Tests for unreadable PDF page detection (Issue #1287).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.unreadable_page_detector import detect_unreadable_pages


def test_detect_unreadable_pages_warns_specifically():
    res = detect_unreadable_pages([
        {"page_number": 1, "text": "Experience: Software Intern"},
        {"page_number": 2, "text": "   "},
        {"page_number": 3, "text": ""},
    ])
    assert res["success"] is True
    assert res["has_unreadable_pages"] is True
    assert res["unreadable_pages"] == [2, 3]
    assert res["readable_pages"] == [1]
    assert "2, 3" in res["warning"]


def test_all_readable_pages_no_warning():
    res = detect_unreadable_pages([
        {"page_number": 1, "text": "Page 1 content"},
        {"page_number": 2, "text": "Page 2 content"},
    ])
    assert res["has_unreadable_pages"] is False
    assert res["warning"] is None
