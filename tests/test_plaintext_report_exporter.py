"""
Tests for plain-text report download (Issue #1290).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.plaintext_report_exporter import format_report_as_plaintext


def test_plaintext_report_has_clear_sections_and_no_html():
    txt = format_report_as_plaintext({
        "title": "Amazon SDE Report",
        "ats_score": 84,
        "summary": "<p>Solid <strong>Python</strong> skills.</p>",
        "strengths": ["Data Structures"],
        "missing_skills": ["Kubernetes"],
        "recommendations": ["Practice system design"],
    })
    assert "AMAZON SDE REPORT" in txt
    assert "SUMMARY" in txt
    assert "ATS SCORE" in txt
    assert "MISSING SKILLS" in txt
    assert "<p>" not in txt
    assert "<strong>" not in txt
    assert "Solid Python skills." in txt
