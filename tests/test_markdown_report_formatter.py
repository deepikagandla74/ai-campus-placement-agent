"""
Tests for Markdown report formatting preservation (Issue #1289).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.markdown_report_formatter import format_report_as_markdown


def test_markdown_preserves_headings_lists_tables_and_code():
    md = format_report_as_markdown({
        "title": "Google SWE Report",
        "summary": "Strong backend fundamentals.",
        "skills": [{"name": "Python", "status": "Matched"}, {"name": "Docker", "status": "Missing"}],
        "recommendations": ["Add unit tests", "Practice system design"],
        "code_example": "def solve():\n    return 42",
        "code_language": "python",
    })
    assert "# Google SWE Report" in md
    assert "## Summary" in md
    assert "| Skill | Status |" in md
    assert "| Python | Matched |" in md
    assert "- Add unit tests" in md
    assert "```python\ndef solve():\n    return 42\n```" in md
