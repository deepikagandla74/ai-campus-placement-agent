"""
Tests for downloadable document-reading diagnostic (Issue #1286).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.document_reading_diagnostic import build_reading_diagnostic


def test_build_reading_diagnostic():
    res = build_reading_diagnostic(
        "my_resume.pdf",
        [
            {"page_number": 1, "text": "John Doe - Software Engineer"},
            {"page_number": 2, "text": ""},
        ],
    )
    assert res["success"] is True
    assert res["for_student_review"] is True
    assert res["total_pages"] == 2
    assert res["page_statuses"][0]["status"] == "Readable"
    assert res["page_statuses"][1]["status"] == "No readable text detected"
    assert "FOR STUDENT REVIEW ONLY" in res["diagnostic_text"]
    assert res["download_filename"] == "my_resume.pdf_reading_diagnostic.txt"
