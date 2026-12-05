"""
PDF Page Rotation Corrector (utils/pdf_rotation_corrector.py)
=============================================================
Inspects each PDF page's /Rotate metadata before text extraction or preview
rendering and normalizes rotated pages (90, 180, 270 degrees) upright (#1282).
"""

from typing import Any, Dict, List


def normalize_page_rotation(page: Any) -> Dict[str, Any]:
    """
    Checks a PyPDF2/pypdf page object's rotation attribute and rotates it
    back to 0 degrees if needed before text extraction.
    """
    raw_rotate = 0
    try:
        raw_rotate = int(page.get("/Rotate", 0) or 0) % 360
    except Exception:
        raw_rotate = 0

    corrected = False
    if raw_rotate != 0 and hasattr(page, "rotate"):
        # Rotate counter-clockwise by raw_rotate (or clockwise by 360 - raw_rotate)
        page.rotate((360 - raw_rotate) % 360)
        corrected = True

    return {
        "original_rotation": raw_rotate,
        "corrected": corrected,
        "normalized_rotation": 0 if corrected else raw_rotate,
    }


def extract_text_with_rotation_correction(reader: Any) -> Dict[str, Any]:
    """
    Iterates through all pages of a PDF reader, normalizes rotation, and extracts text.
    """
    pages_output: List[Dict[str, Any]] = []
    full_text_parts: List[str] = []

    for idx, page in enumerate(reader.pages, start=1):
        rot_info = normalize_page_rotation(page)
        text = page.extract_text() or ""
        pages_output.append({
            "page_number": idx,
            "original_rotation": rot_info["original_rotation"],
            "rotation_corrected": rot_info["corrected"],
            "text": text,
        })
        if text.strip():
            full_text_parts.append(text.strip())

    return {
        "success": True,
        "total_pages": len(pages_output),
        "corrected_pages_count": sum(1 for p in pages_output if p["rotation_corrected"]),
        "pages": pages_output,
        "full_text": "\n\n".join(full_text_parts),
    }
