"""
CSV Formula Injection Sanitizer (utils/csv_formula_sanitizer.py)
================================================================
Escapes spreadsheet formula trigger characters (=, +, -, @, tab, CR) in
exported CSV cells so user-supplied values cannot execute as formulas when
opened in Excel or Google Sheets (#1291).
"""

import csv
import io
from typing import Any, Iterable, List

FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sanitize_csv_cell(value: Any) -> str:
    """
    Safely escapes a single CSV cell if it starts with a formula-triggering character.
    """
    if value is None:
        return ""
    text = str(value)
    if text and text[0] in FORMULA_PREFIXES:
        return "'" + text
    return text


def export_safe_csv(headers: List[str], rows: Iterable[Iterable[Any]]) -> str:
    """
    Renders headers and rows into a formula-safe CSV string.
    """
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([sanitize_csv_cell(h) for h in headers])
    for row in rows:
        writer.writerow([sanitize_csv_cell(cell) for cell in row])
    return output.getvalue()
