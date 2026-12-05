"""
Tests for frontend build sync checker (Issue #1316).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.check_frontend_sync import verify_build_matches_source


def test_detects_out_of_date_frontend_build():
    ok = verify_build_matches_source("console.log('v1');", "console.log('v1');")
    assert ok["in_sync"] is True

    stale = verify_build_matches_source("console.log('v2');", "console.log('v1');")
    assert stale["in_sync"] is False
    assert "rebuild" in stale["message"].lower()
