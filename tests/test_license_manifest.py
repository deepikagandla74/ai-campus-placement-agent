"""
Tests for dependency license manifest generation (Issue #1315).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.generate_license_manifest import collect_dependency_licenses


def test_collect_dependency_licenses_returns_sorted_entries():
    entries = collect_dependency_licenses()
    assert len(entries) > 0
    names = [e["name"].lower() for e in entries]
    assert names == sorted(names)
    assert all("license" in e and "version" in e for e in entries)
