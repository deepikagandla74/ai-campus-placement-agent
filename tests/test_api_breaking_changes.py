"""
Tests for pre-release API breaking-change checker (Issue #1279).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.check_api_breaking_changes import compare_api_schemas


def test_detects_removed_endpoint_and_changed_fields():
    baseline = {
        "/api/homepage/summary": {"success": "bool", "summary": "dict"},
        "/api/legacy": {"ok": "bool"},
    }
    current = {
        "/api/homepage/summary": {"success": "bool", "summary": "str"},
    }
    res = compare_api_schemas(baseline, current)
    assert res["has_breaking_changes"] is True
    types = {c["type"] for c in res["breaking_changes"]}
    assert "removed_endpoint" in types
    assert "changed_field_type" in types


def test_additive_changes_are_non_breaking():
    baseline = {"/api/health": {"status": "str"}}
    current = {"/api/health": {"status": "str", "version": "str"}}
    res = compare_api_schemas(baseline, current)
    assert res["has_breaking_changes"] is False
