"""
Unreadable Page Detector (utils/unreadable_page_detector.py)
============================================================
Checks each page of an uploaded multi-page resume and identifies pages that
produced no readable text, returning page-specific warnings so students can
review the file before trusting analysis results (#1287).
"""

from typing import Any, Dict, List


def detect_unreadable_pages(pages: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Inspects per-page extracted text and flags pages with no readable text.
    """
    unreadable_pages: List[int] = []
    readable_pages: List[int] = []

    for idx, page in enumerate(pages, start=1):
        page_num = int(page.get("page_number", idx))
        text = (page.get("text") or "").strip()
        if not text:
            unreadable_pages.append(page_num)
        else:
            readable_pages.append(page_num)

    warning = None
    if unreadable_pages:
        page_list_str = ", ".join(str(p) for p in unreadable_pages)
        warning = (
            f"No readable text was found on page(s): {page_list_str}. "
            "Those pages may be scanned images or blank—please review your file before relying on the results."
        )

    return {
        "success": True,
        "total_pages": len(pages),
        "readable_pages": readable_pages,
        "unreadable_pages": unreadable_pages,
        "has_unreadable_pages": len(unreadable_pages) > 0,
        "warning": warning,
    }
