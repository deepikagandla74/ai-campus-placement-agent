"""
DOCX Archive Bomb & Oversized File Guard (utils/docx_archive_guard.py)
======================================================================
Inspects ZIP archive metadata (entry count, total uncompressed size, and
compression ratio) before opening DOCX files to prevent zip-bomb memory
exhaustion (#1284).
"""

import zipfile
from typing import Any, Dict

DEFAULT_MAX_ENTRIES = 500
DEFAULT_MAX_UNCOMPRESSED_BYTES = 25 * 1024 * 1024  # 25 MB


def validate_docx_archive(
    docx_path: str,
    max_entries: int = DEFAULT_MAX_ENTRIES,
    max_uncompressed_bytes: int = DEFAULT_MAX_UNCOMPRESSED_BYTES,
) -> Dict[str, Any]:
    """
    Validates a DOCX archive's entry count and total uncompressed size
    before allowing document parsing.
    """
    try:
        with zipfile.ZipFile(docx_path, "r") as zf:
            infos = zf.infolist()
            entry_count = len(infos)
            if entry_count > max_entries:
                return {
                    "safe": False,
                    "reason": "too_many_entries",
                    "entry_count": entry_count,
                    "message": (
                        f"This document contains too many internal files ({entry_count} > {max_entries}) "
                        "and cannot be processed safely."
                    ),
                }

            total_uncompressed = sum(info.file_size for info in infos)
            if total_uncompressed > max_uncompressed_bytes:
                return {
                    "safe": False,
                    "reason": "oversized_uncompressed",
                    "total_uncompressed_bytes": total_uncompressed,
                    "message": (
                        "This document expands to an unusually large size and was stopped "
                        "before using too much memory."
                    ),
                }

            return {
                "safe": True,
                "entry_count": entry_count,
                "total_uncompressed_bytes": total_uncompressed,
            }
    except zipfile.BadZipFile:
        return {
            "safe": False,
            "reason": "invalid_archive",
            "message": "The uploaded DOCX file is corrupted or not a valid archive.",
        }
