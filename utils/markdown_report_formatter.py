"""
Markdown Report Formatter (utils/markdown_report_formatter.py)
==============================================================
Renders structured placement reports as clean, readable Markdown preserving
headings, bullet lists, tables, and fenced code blocks (#1289).
"""

from typing import Any, Dict, List


def format_report_as_markdown(report: Dict[str, Any]) -> str:
    """
    Converts a structured placement report dictionary into well-formatted
    Markdown with headings, lists, tables, and code blocks.
    """
    title = report.get("title", "Placement Analysis Report")
    lines: List[str] = [f"# {title}", ""]

    if report.get("summary"):
        lines.extend(["## Summary", "", str(report["summary"]).strip(), ""])

    skills = report.get("skills", [])
    if skills:
        lines.extend(["## Skills Breakdown", "", "| Skill | Status |", "| --- | --- |"])
        for item in skills:
            if isinstance(item, dict):
                lines.append(f"| {item.get('name', '')} | {item.get('status', '')} |")
            else:
                lines.append(f"| {item} | Listed |")
        lines.append("")

    recommendations = report.get("recommendations", [])
    if recommendations:
        lines.extend(["## Recommendations", ""])
        for rec in recommendations:
            lines.append(f"- {rec}")
        lines.append("")

    code_example = report.get("code_example")
    if code_example:
        lang = report.get("code_language", "python")
        lines.extend(["## Code Example", "", f"```{lang}", str(code_example).rstrip(), "```", ""])

    return "\n".join(lines).rstrip() + "\n"
