"""
Tests for macro-enabled document rejection (Issue #1285).
"""
import os
import sys
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.macro_document_guard import check_macro_enabled_document


def test_docm_extension_rejected_with_guidance():
    res = check_macro_enabled_document("resume.docm")
    assert res["accepted"] is False
    assert res["reason"] == "macro_enabled_extension"
    assert ".pdf" in res["accepted_formats"]
    assert ".docx" in res["accepted_formats"]
    assert "not accepted" in res["message"].lower()


def test_embedded_vba_project_rejected(tmp_path):
    fake_docx = tmp_path / "disguised.docx"
    with zipfile.ZipFile(fake_docx, "w") as zf:
        zf.writestr("word/document.xml", "<w:document/>")
        zf.writestr("word/vbaProject.bin", b"macro-bytes")

    res = check_macro_enabled_document("disguised.docx", str(fake_docx))
    assert res["accepted"] is False
    assert res["reason"] == "embedded_vba_macro"


def test_clean_pdf_accepted():
    res = check_macro_enabled_document("resume.pdf")
    assert res["accepted"] is True
