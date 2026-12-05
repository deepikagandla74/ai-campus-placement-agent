"""
Tests for DOCX archive bomb protection (Issue #1284).
"""
import os
import sys
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.docx_archive_guard import validate_docx_archive


def test_safe_docx_passes(tmp_path):
    docx_file = tmp_path / "safe.docx"
    with zipfile.ZipFile(docx_file, "w") as zf:
        zf.writestr("word/document.xml", "<w:document>Hello</w:document>")

    res = validate_docx_archive(str(docx_file))
    assert res["safe"] is True
    assert res["entry_count"] == 1


def test_oversized_docx_is_blocked(tmp_path):
    docx_file = tmp_path / "bomb.docx"
    with zipfile.ZipFile(docx_file, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", "A" * 2048)

    res = validate_docx_archive(str(docx_file), max_uncompressed_bytes=1024)
    assert res["safe"] is False
    assert res["reason"] == "oversized_uncompressed"
    assert "unusually large" in res["message"].lower()


def test_too_many_entries_is_blocked(tmp_path):
    docx_file = tmp_path / "many.docx"
    with zipfile.ZipFile(docx_file, "w") as zf:
        for i in range(5):
            zf.writestr(f"word/f_{i}.xml", "x")

    res = validate_docx_archive(str(docx_file), max_entries=3)
    assert res["safe"] is False
    assert res["reason"] == "too_many_entries"
