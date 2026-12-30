"""HTTP-request response analyzer for status-code and header debugging."""
from __future__ import annotations

from typing import Dict, List


def analyze_http_response(status_code: int, headers: Dict[str, str]) -> Dict[str, object]:
    lower_headers = {k.lower(): v for k, v in headers.items()}
    category = f"{status_code // 100}xx"
    warnings: List[str] = []
    if "content-type" not in lower_headers:
        warnings.append("missing_content_type_header")
    if status_code >= 500:
        warnings.append("server_error")
    elif status_code == 429:
        warnings.append("rate_limited")
    return {"status_code": status_code, "category": category, "warnings": warnings}
