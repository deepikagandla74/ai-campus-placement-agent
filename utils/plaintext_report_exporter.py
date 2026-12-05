"""
Plain-Text Report Exporter (utils/plaintext_report_exporter.py)
==============================================================
Generates clean, readable plain-text copies of placement reports with clear
section headings and zero HTML/web markup for simple text editors and
assistive tools (#1290).
"""

import re
from typing import Any, Dict, List


def _strip_html(text: str) -> str:
    return re.sub(r"<[^>]+>", "", text or "").strip()


def format_report_as_plaintext(report: Dict[str, Any]) -> str:
    """
    Converts a structured placement report dictionary into clean plain text
    with clear section headers and no HTML markup.
    """
    title = _strip_html(str(report.get("title", "Placement Analysis Report")))
    lines: List[str] = [title.upper(), "=" * len(title), ""]

    if report.get("ats_score") is not None:
        lines.extend(["ATS SCORE", "---------", f"Score: {report['ats_score']}/100", ""])

    if report.get("summary"):
        lines.extend(["SUMMARY", "-------", _strip_html(str(report["summary"])), ""])

    strengths = report.get("strengths", [])
    if strengths:
        lines.extend(["STRENGTHS", "---------"])
        for s in strengths:
            lines.append(f"* {_strip_html(str(s))}")
        lines.append("")

    gaps = report.get("missing_skills", [])
    if gaps:
        lines.extend(["MISSING SKILLS", "--------------"])
        for g in gaps:
            lines.append(f"* {_strip_html(str(g))}")
        lines.append("")

    recommendations = report.get("recommendations", [])
    if recommendations:
        lines.extend(["RECOMMENDATIONS", "---------------"])
        for idx, rec in enumerate(recommendations, start=1):
            lines.append(f"{idx}. {_strip_html(str(rec))}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"
