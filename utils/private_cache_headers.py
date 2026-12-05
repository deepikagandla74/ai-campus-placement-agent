"""
Private Page Cache-Control Helper (utils/private_cache_headers.py)
==================================================================
Applies strict Cache-Control, Pragma, and Expires headers on private
student/admin responses so shared browsers cannot reuse cached pages
after sign-out (#1295).
"""

from typing import Any

PRIVATE_PREFIXES = (
    "/dashboard",
    "/profile",
    "/settings",
    "/tracker",
    "/reports",
    "/interview",
    "/admin",
    "/api/",
)


def is_private_path(path: str) -> bool:
    p = (path or "").lower()
    return any(p.startswith(prefix) for prefix in PRIVATE_PREFIXES)


def apply_no_store_headers(response: Any, path: str = "") -> Any:
    """
    Sets no-store cache headers on private responses.
    """
    if not path or is_private_path(path):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response
