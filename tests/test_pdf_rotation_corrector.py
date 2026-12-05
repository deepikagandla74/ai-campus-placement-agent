"""
Tests for PDF page rotation correction (Issue #1282).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.pdf_rotation_corrector import extract_text_with_rotation_correction


class _MockPage:
    def __init__(self, rotate_deg: int, text: str):
        self.meta = {"/Rotate": rotate_deg}
        self._text = text
        self.rotated_by = 0

    def get(self, key, default=0):
        return self.meta.get(key, default)

    def rotate(self, angle):
        self.rotated_by = angle
        self.meta["/Rotate"] = (self.meta["/Rotate"] + angle) % 360

    def extract_text(self):
        return self._text


class _MockReader:
    def __init__(self, pages):
        self.pages = pages


def test_rotated_pdf_pages_are_corrected():
    reader = _MockReader([
        _MockPage(90, "Page 1 upright text"),
        _MockPage(0, "Page 2 normal text"),
        _MockPage(270, "Page 3 sideways text"),
    ])

    res = extract_text_with_rotation_correction(reader)
    assert res["success"] is True
    assert res["total_pages"] == 3
    assert res["corrected_pages_count"] == 2
    assert res["pages"][0]["rotation_corrected"] is True
    assert res["pages"][1]["rotation_corrected"] is False
    assert "Page 1 upright text" in res["full_text"]
