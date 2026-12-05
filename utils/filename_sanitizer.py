"""
Uploaded Filename Sanitizer (utils/filename_sanitizer.py)
=========================================================
Separates a safe student-facing display name from a safe server-side stored
filename, stripping path separators, control characters, OS-reserved names
(CON, PRN, NUL, etc.), and unsafe Unicode (#1298).
"""

import os
import re
import unicodedata
import uuid
from typing import Dict

WINDOWS_RESERVED = {
    "CON", "PRN", "AUX", "NUL",
    "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
    "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
}


def sanitize_uploaded_filename(raw_filename: str) -> Dict[str, str]:
    """
    Returns both `display_name` (safe for UI) and `stored_name` (safe for disk).
    """
    normalized = unicodedata.normalize("NFKC", raw_filename or "resume.pdf")
    # Remove control characters
    no_ctrl = "".join(ch for ch in normalized if ord(ch) >= 32 and ch != "\x7f")
    # Strip directory traversal / path separators
    base = no_ctrl.replace("\\", "/").split("/")[-1].strip()
    if not base:
        base = "resume.pdf"

    stem, ext = os.path.splitext(base)
    safe_ext = re.sub(r"[^a-zA-Z0-9.]", "", ext).lower()
    safe_stem = re.sub(r"[^a-zA-Z0-9._-]", "_", stem).strip("._") or "upload"

    if safe_stem.upper() in WINDOWS_RESERVED:
        safe_stem = f"file_{safe_stem}"

    display_name = f"{safe_stem}{safe_ext}"
    stored_name = f"{uuid.uuid4().hex[:12]}_{display_name}"
    return {
        "display_name": display_name,
        "stored_name": stored_name,
    }
