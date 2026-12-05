"""
Tests for safe browser file download headers (Issue #1301).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from flask import Flask, make_response
from utils.download_headers import apply_safe_download_headers


def test_safe_download_headers_applied():
    app = Flask(__name__)
    with app.test_request_context("/download"):
        resp = make_response("col1,col2\n1,2\n")
        apply_safe_download_headers(resp, "report;evil.csv", "text/csv; charset=utf-8")
        assert resp.headers["Content-Disposition"] == 'attachment; filename="report_evil.csv"'
        assert resp.headers["X-Content-Type-Options"] == "nosniff"
        assert resp.headers["Content-Security-Policy"] == "sandbox"
        assert resp.headers["Content-Type"].startswith("text/csv")
