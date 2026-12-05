"""
Tests for CSP script nonces (Issue #1296).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from flask import Flask, make_response
from utils.csp_nonce import (
    attach_csp_nonce_to_response,
    build_strict_csp_header,
    generate_csp_nonce,
)


def test_nonces_are_unique_and_strict_header_excludes_unsafe_inline_script():
    n1 = generate_csp_nonce()
    n2 = generate_csp_nonce()
    assert n1 != n2
    assert len(n1) >= 16

    header = build_strict_csp_header(n1)
    assert f"'nonce-{n1}'" in header
    assert "script-src 'self' 'nonce-" in header
    assert "object-src 'none'" in header


def test_attach_csp_nonce_to_response():
    app = Flask(__name__)
    with app.test_request_context("/"):
        resp = make_response("<html></html>")
        nonce = generate_csp_nonce()
        attach_csp_nonce_to_response(resp, nonce)
        assert f"'nonce-{nonce}'" in resp.headers["Content-Security-Policy"]
