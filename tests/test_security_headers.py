"""
Test suite verifying HTTP response security headers and Content Security Policy (CSP).

Checks:
- Presence and correctness of Content-Security-Policy (CSP)
- X-Content-Type-Options: nosniff
- X-Frame-Options: SAMEORIGIN
- Referrer-Policy: strict-origin-when-cross-origin
- Permissions-Policy directives
- Compatibility with Bootstrap CDN and local static scripts across key routes
"""

import pytest
from app import app


KEY_GET_ROUTES = ["/", "/login", "/status", "/api/health", "/api/companies/General"]


def _assert_security_headers(res):
    assert res.headers.get("X-Content-Type-Options") == "nosniff"
    assert res.headers.get("X-Frame-Options") == "SAMEORIGIN"
    assert res.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    assert "microphone" in res.headers.get("Permissions-Policy", "")

    csp = res.headers.get("Content-Security-Policy", "")
    assert "default-src 'self'" in csp
    assert "script-src" in csp and "'self'" in csp and "https://cdn.jsdelivr.net" in csp
    assert "style-src" in csp and "'self'" in csp and "https://cdn.jsdelivr.net" in csp
    assert "font-src" in csp and "https://cdn.jsdelivr.net" in csp and "https://cdnjs.cloudflare.com" in csp
    assert "frame-ancestors 'self'" in csp
    assert "object-src 'none'" in csp


def test_security_headers_present_on_index_route():
    """Verify standard GET / response includes all configured defense-in-depth security headers."""
    app.config["TESTING"] = True
    with app.test_client() as client:
        res = client.get("/")
        assert res.status_code == 200
        _assert_security_headers(res)
        html = res.get_data(as_text=True)
        assert "bootstrap" in html.lower()


def test_security_headers_present_on_api_route():
    """Verify API responses also inherit the global security headers."""
    app.config["TESTING"] = True
    with app.test_client() as client:
        res = client.get("/api/companies/General")
        _assert_security_headers(res)


@pytest.mark.parametrize("route", KEY_GET_ROUTES)
def test_security_headers_present_on_key_routes(route):
    """Verify key web and API routes include all required security headers."""
    app.config["TESTING"] = True
    with app.test_client() as client:
        res = client.get(route)
        assert res.status_code in (200, 302, 503)
        _assert_security_headers(res)
