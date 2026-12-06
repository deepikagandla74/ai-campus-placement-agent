"""
Tests for checksum manifests on downloadable data packages (Issue #1276).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.package_checksum_manifest import (
    build_checksum_manifest,
    verify_package_against_manifest,
)


def test_manifest_generation_and_tamper_detection():
    files = {
        "profile.json": b'{"name": "Student"}',
        "applications.csv": b"company,status\nGoogle,Applied\n",
    }
    manifest = build_checksum_manifest(files)
    assert manifest["total_files"] == 2
    assert "sha256sum" in manifest["verification_instructions"]
    assert verify_package_against_manifest(files, manifest) is True

    tampered = dict(files)
    tampered["profile.json"] = b'{"name": "Tampered"}'
    assert verify_package_against_manifest(tampered, manifest) is False
