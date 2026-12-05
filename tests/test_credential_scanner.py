"""
Tests for CI credential scanner on test files (Issue #1314).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.check_test_credentials import scan_text_for_credentials


def test_detects_real_looking_key_and_allows_marked_example():
    real_like = "API_KEY = 'AIzaSyD-12345678901234567890123456789012345'"
    findings = scan_text_for_credentials(real_like)
    assert len(findings) == 1
    assert findings[0]["pattern"] == "google_api_key"

    marked_example = "API_KEY = 'AIzaSyD-12345678901234567890123456789012345'  # fake example"
    assert scan_text_for_credentials(marked_example) == []
