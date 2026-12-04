"""Data-driven online interview setup & etiquette checklist service."""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional


DEFAULT_DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "online_interview_checklist.json"


def load_online_interview_content(data_path: Optional[Path] = None) -> Dict[str, Any]:
    """Load checklist groups and etiquette guide strictly from the JSON data file."""
    path = Path(data_path) if data_path else DEFAULT_DATA_PATH
    raw = json.loads(path.read_text(encoding="utf-8"))
    return {
        "title": raw.get("title", ""),
        "subtitle": raw.get("subtitle", ""),
        "checklist_groups": raw.get("checklist_groups", []),
        "etiquette_guide": raw.get("etiquette_guide", []),
    }


def build_printable_checklist(
    ticked_ids: Optional[Iterable[str]] = None,
    *,
    only_unticked: bool = True,
    data_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Build a printable HTML and Markdown checklist from the data file.

    When ``only_unticked`` is True (default), only unticked items appear in the
    printable checklist so students can focus on remaining setup tasks.
    """
    content = load_online_interview_content(data_path=data_path)
    ticked_set = {str(item) for item in (ticked_ids or [])}

    printable_groups: List[Dict[str, Any]] = []
    unticked_count = 0
    total_count = 0

    for group in content["checklist_groups"]:
        filtered_items = []
        for item in group.get("items", []):
            total_count += 1
            is_ticked = item.get("id") in ticked_set
            if not is_ticked:
                unticked_count += 1
            if not only_unticked or not is_ticked:
                filtered_items.append({**item, "ticked": is_ticked})
        if filtered_items:
            printable_groups.append({
                "id": group.get("id", ""),
                "title": group.get("title", ""),
                "items": filtered_items,
            })

    title_esc = html.escape(content["title"])
    html_parts = [
        "<!DOCTYPE html><html lang='en'><head><meta charset='UTF-8'>",
        f"<title>{title_esc}</title>",
        "<style>body{font-family:Arial,sans-serif;max-width:760px;margin:24px auto;padding:0 16px;color:#111;}",
        "h1{font-size:22px;margin-bottom:4px;}h2{font-size:17px;margin-top:20px;border-bottom:1px solid #ddd;padding-bottom:4px;}",
        "ul{list-style:none;padding-left:0;}li{margin:8px 0;}</style></head><body>",
        f"<h1>{title_esc}</h1>",
        f"<p>{html.escape(content['subtitle'])}</p>",
    ]

    if not printable_groups:
        html_parts.append("<p><strong>All checklist items are completed!</strong></p>")
    else:
        for grp in printable_groups:
            html_parts.append(f"<h2>{html.escape(grp['title'])}</h2><ul>")
            for it in grp["items"]:
                box = "&#9745;" if it["ticked"] else "&#9744;"
                html_parts.append(
                    f"<li>{box} <strong>{html.escape(it.get('topic', ''))}:</strong> {html.escape(it.get('label', ''))}</li>"
                )
            html_parts.append("</ul>")

    html_parts.append("<h2>Etiquette Guide</h2>")
    for sec in content["etiquette_guide"]:
        html_parts.append(f"<h3>{html.escape(sec.get('title', ''))}</h3><ul>")
        for tip in sec.get("tips", []):
            html_parts.append(f"<li>&bull; {html.escape(tip)}</li>")
        html_parts.append("</ul>")

    html_parts.append("</body></html>")

    return {
        "title": content["title"],
        "unticked_count": unticked_count,
        "total_count": total_count,
        "groups": printable_groups,
        "etiquette_guide": content["etiquette_guide"],
        "printable_html": "".join(html_parts),
    }
