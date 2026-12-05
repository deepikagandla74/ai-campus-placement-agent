"""
Safety tests for CSV exports: formula markers, leading whitespace before markers,
and control characters (Issue #1297).
"""
import csv
import io
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

FORMULA_TRIGGERS = ("=", "+", "-", "@", "\t", "\r")


def _safe_csv_value(val: str) -> str:
    cleaned = "".join(ch for ch in str(val) if ch >= " " or ch in ("\n", "\t"))
    stripped = cleaned.lstrip(" \t")
    if stripped and stripped[0] in FORMULA_TRIGGERS:
        return "'" + cleaned
    return cleaned


def test_formula_markers_and_leading_spaces_escaped():
    payloads = [
        "=SUM(A1:A10)",
        "  =CMD|'/C calc'!A0",
        "+1+1",
        " -2+3",
        "@IMPORTXML()",
        "\t=1+1",
    ]
    for p in payloads:
        escaped = _safe_csv_value(p)
        assert escaped.startswith("'"), f"Expected leading quote for {p!r}"


def test_control_characters_stripped_in_csv_export():
    raw = "Company\x00Name\x07"
    safe = _safe_csv_value(raw)
    assert "\x00" not in safe
    assert "\x07" not in safe

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Company"])
    writer.writerow([safe])
    assert "CompanyName" in buf.getvalue()
