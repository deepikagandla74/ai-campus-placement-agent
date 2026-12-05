"""
Tests for preventing shared browser caching of private pages (Issue #1295).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from flask import Flask, make_response
from utils.private_cache_headers import apply_no_store_headers, is_private_path


def test_private_paths_receive_no_store_headers():
    app = Flask(__name__)
    with app.test_request_context("/dashboard"):
        resp = make_response("private student data")
        apply_no_store_headers(resp, "/dashboard")
        cc = resp.headers["Cache-Control"]
        assert "no-store" in cc
        assert "no-cache" in cc
        assert "private" in cc
        assert resp.headers["Pragma"] == "no-cache"
        assert resp.headers["Expires"] == "0"


def test_public_path_not_forced_no_store():
    assert is_private_path("/static/css/style.css") is False
    assert is_private_path("/reports/123") is True
