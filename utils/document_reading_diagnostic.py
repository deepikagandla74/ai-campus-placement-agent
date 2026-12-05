"""
Document-Reading Diagnostic Generator (utils/document_reading_diagnostic.py)
============================================================================
Builds a downloadable diagnostic report for students containing extracted text
and a simple status for each page, clearly marked for student review without
exposing server settings or other users' data (#1286).
"""

from datetime import datetime, timezone
from typing import Any, Dict, List


def build_reading_diagnostic(
    filename: str,
    pages: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Generates a student-safe diagnostic payload and downloadable text report.
    Each entry in `pages` should contain `page_number` and `text`.
    """
    now_iso = datetime.now(timezone.utc).isoformat()
    page_summaries: List[Dict[str, Any]] = []
    lines: List[str] = [
        "DOCUMENT READING DIAGNOSTIC (FOR STUDENT REVIEW ONLY)",
        f"File: {filename}",
        f"Generated At (UTC): {now_iso}",
        "Note: This diagnostic reflects only what was read from your uploaded file.",
        "=" * 60,
        "",
    ]

    for idx, p in enumerate(pages, start=1):
        p_num = p.get("page_number", idx)
        text = (p.get("text") or "").strip()
        status = "Readable" if text else "No readable text detected"
        page_summaries.append({
            "page_number": p_num,
            "status": status,
            "character_count": len(text),
        })
        lines.append(f"--- Page {p_num} | Status: {status} ({len(text)} chars) ---")
        lines.append(text if text else "[No text extracted from this page]")
        lines.append("")

    return {
        "success": True,
        "filename": filename,
        "for_student_review": True,
        "generated_at": now_iso,
        "total_pages": len(page_summaries),
        "page_statuses": page_summaries,
        "diagnostic_text": "\n".join(lines),
        "download_filename": f"{filename}_reading_diagnostic.txt",
    }
