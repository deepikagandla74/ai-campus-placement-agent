"""
Tests for data export field explanations (Issue #1292).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.export_manifest_explainer import get_export_field_explanation


def test_export_manifest_explains_included_and_excluded():
    res = get_export_field_explanation("full_account_zip")
    assert res["success"] is True
    assert len(res["included_fields"]) >= 3
    assert len(res["excluded_fields"]) >= 2
    assert any("password" in f.lower() for f in res["excluded_fields"])


def test_unknown_export_type_returns_error():
    res = get_export_field_explanation("unknown_type")
    assert res["success"] is False
    assert "available_types" in res
