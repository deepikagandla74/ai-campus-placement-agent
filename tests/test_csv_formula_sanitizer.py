"""
Tests for CSV formula injection protection (Issue #1291).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.csv_formula_sanitizer import export_safe_csv, sanitize_csv_cell


def test_sanitize_csv_cell_escapes_formula_prefixes():
    assert sanitize_csv_cell("=CMD|'/C calc'!A0") == "'=CMD|'/C calc'!A0"
    assert sanitize_csv_cell("+1+1") == "'+1+1"
    assert sanitize_csv_cell("-2+3") == "'-2+3"
    assert sanitize_csv_cell("@SUM(A1:A2)") == "'@SUM(A1:A2)"
    assert sanitize_csv_cell("Normal Company") == "Normal Company"
    assert sanitize_csv_cell(None) == ""


def test_export_safe_csv():
    csv_out = export_safe_csv(
        ["Company", "Notes"],
        [
            ["Acme Corp", "=HYPERLINK(\"http://evil.com\",\"Click\")"],
            ["Beta Inc", "Applied on time"],
        ],
    )
    assert "'=HYPERLINK" in csv_out
    assert "Applied on time" in csv_out
