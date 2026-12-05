"""
Tests for safe link types in displayed content (Issue #1300).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.link_sanitizer import is_safe_display_url, sanitize_markdown_links


def test_unsafe_schemes_blocked():
    assert is_safe_display_url("https://github.com/student") is True
    assert is_safe_display_url("mailto:student@example.com") is True
    assert is_safe_display_url("javascript:alert(1)") is False
    assert is_safe_display_url("data:text/html,<script>alert(1)</script>") is False
    assert is_safe_display_url("vbscript:msgbox(1)") is False


def test_sanitize_markdown_links_strips_unsafe_links_to_plain_text():
    raw = "Check [GitHub](https://github.com/a) and [Evil](javascript:alert(1))."
    cleaned = sanitize_markdown_links(raw)
    assert "[GitHub](https://github.com/a)" in cleaned
    assert "javascript:" not in cleaned
    assert "Evil" in cleaned
