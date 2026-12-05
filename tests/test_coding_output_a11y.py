"""
Tests for keyboard-usable coding practice output (Issue #1308).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.coding_output_a11y import format_accessible_coding_output


def test_coding_output_has_logical_focus_order_and_tabindex():
    res = format_accessible_coding_output(stdout="All 3 tests passed", stderr="", passed=True)
    assert res["focus_order"] == [
        "problem-statement",
        "code-editor",
        "run-code-btn",
        "execution-results",
        "execution-errors",
    ]
    assert res["results_panel"]["tabindex"] == 0
    assert res["results_panel"]["aria_live"] == "polite"

    err_res = format_accessible_coding_output(stdout="", stderr="SyntaxError: invalid syntax", passed=False)
    assert err_res["errors_panel"]["tabindex"] == 0
    assert err_res["errors_panel"]["role"] == "alert"
