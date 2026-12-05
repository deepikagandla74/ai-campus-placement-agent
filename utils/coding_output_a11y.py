"""
Keyboard-Usable Coding Practice Output Helper (utils/coding_output_a11y.py)
===========================================================================
Provides structured, keyboard-focusable output regions (tabindex="0",
role="region", aria-live) and logical focus-order metadata for coding
practice problems, editors, run buttons, stdout, and error panels (#1308).
"""

from typing import Any, Dict, List

CODING_FOCUS_ORDER: List[str] = [
    "problem-statement",
    "code-editor",
    "run-code-btn",
    "execution-results",
    "execution-errors",
]


def format_accessible_coding_output(
    stdout: str = "",
    stderr: str = "",
    passed: bool = True,
) -> Dict[str, Any]:
    return {
        "success": True,
        "passed": passed,
        "focus_order": CODING_FOCUS_ORDER,
        "results_panel": {
            "id": "execution-results",
            "tabindex": 0,
            "role": "region",
            "aria_live": "polite",
            "aria_label": "Code execution output",
            "text": stdout,
        },
        "errors_panel": {
            "id": "execution-errors",
            "tabindex": 0,
            "role": "alert" if stderr else "region",
            "aria_live": "assertive" if stderr else "off",
            "aria_label": "Code execution errors",
            "text": stderr,
        },
    }
