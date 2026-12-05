"""
CSP Nonce Generator & Header Builder (utils/csp_nonce.py)
=========================================================
Generates per-request cryptographic nonces for Content-Security-Policy
`script-src` directives so approved inline scripts can execute without
enabling `'unsafe-inline'` (#1296).
"""

import base64
import os
from typing import Any


def generate_csp_nonce() -> str:
    """Generates a 128-bit URL-safe base64 nonce for a single HTTP response."""
    return base64.b64encode(os.urandom(16)).decode("ascii")


def build_strict_csp_header(nonce: str) -> str:
    """Builds a strict Content-Security-Policy header using the per-page nonce."""
    return (
        f"default-src 'self'; "
        f"script-src 'self' 'nonce-{nonce}'; "
        f"style-src 'self' 'unsafe-inline'; "
        f"object-src 'none'; "
        f"base-uri 'self';"
    )


def attach_csp_nonce_to_response(response: Any, nonce: str) -> Any:
    response.headers["Content-Security-Policy"] = build_strict_csp_header(nonce)
    return response
