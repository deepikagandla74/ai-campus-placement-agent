"""
Tests for uploaded filename sanitization (Issue #1298).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.filename_sanitizer import sanitize_uploaded_filename


def test_path_separators_and_traversal_stripped():
    res = sanitize_uploaded_filename("../../etc/passwd\\..\\resume.pdf")
    assert "/" not in res["display_name"]
    assert "\\" not in res["display_name"]
    assert res["display_name"] == "resume.pdf"
    assert res["stored_name"].endswith("_resume.pdf")


def test_control_chars_and_reserved_os_names_cleaned():
    res = sanitize_uploaded_filename("CON\x00\x07.pdf")
    assert "\x00" not in res["display_name"]
    assert not res["display_name"].upper().startswith("CON.")
    assert res["display_name"] == "file_CON.pdf"
