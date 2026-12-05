"""
Safe Browser Download Headers Helper (utils/download_headers.py)
================================================================
Applies `Content-Disposition: attachment`, `X-Content-Type-Options: nosniff`,
and explicit `Content-Type` headers so browsers treat downloaded reports and
files as downloads rather than executable web pages (#1301).
"""

import re
from typing import Any


def apply_safe_download_headers(
    response: Any,
    filename: str,
    content_type: str = "application/octet-stream",
) -> Any:
    safe_name = re.sub(r"[^a-zA-Z0-9._-]", "_", (filename or "download.bin").strip())
    response.headers["Content-Type"] = content_type
    response.headers["Content-Disposition"] = f'attachment; filename="{safe_name}"'
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = "sandbox"
    return response
