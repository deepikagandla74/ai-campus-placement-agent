"""
Macro-Enabled Document Rejection Guard (utils/macro_document_guard.py)
======================================================================
Detects macro-enabled Office documents (.docm, .dotm, .xlsm, .pptm, or
vbaProject.bin inside OOXML archives) and rejects them without executing
any macros, explaining which formats are accepted (#1285).
"""

import os
import zipfile
from typing import Any, Dict

MACRO_EXTENSIONS = {".docm", ".dotm", ".xlsm", ".xltm", ".pptm", ".potm"}
ACCEPTED_FORMATS = [".pdf", ".docx", ".txt"]


def check_macro_enabled_document(filename: str, file_path: str = "") -> Dict[str, Any]:
    """
    Checks filename extension and (if provided) OOXML archive contents for
    macro-enabled payloads. Never executes macros.
    """
    ext = os.path.splitext((filename or "").strip())[1].lower()
    if ext in MACRO_EXTENSIONS:
        return {
            "accepted": False,
            "reason": "macro_enabled_extension",
            "detected_extension": ext,
            "accepted_formats": ACCEPTED_FORMATS,
            "message": (
                f"Macro-enabled files ({ext}) are not accepted for security reasons. "
                f"Please upload your resume as a standard {', '.join(ACCEPTED_FORMATS)} file."
            ),
        }

    if file_path and os.path.exists(file_path) and zipfile.is_zipfile(file_path):
        with zipfile.ZipFile(file_path, "r") as zf:
            if any("vbaproject.bin" in name.lower() for name in zf.namelist()):
                return {
                    "accepted": False,
                    "reason": "embedded_vba_macro",
                    "detected_extension": ext or ".docx",
                    "accepted_formats": ACCEPTED_FORMATS,
                    "message": (
                        "This document contains embedded macros (vbaProject.bin) and cannot be accepted. "
                        f"Please save it as a standard {', '.join(ACCEPTED_FORMATS)} file."
                    ),
                }

    return {
        "accepted": True,
        "accepted_formats": ACCEPTED_FORMATS,
    }
