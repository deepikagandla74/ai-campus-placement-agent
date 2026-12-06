"""
Tests for pluggable file storage backend (Issue #1275).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.storage_backend import get_storage_backend


def test_local_and_object_backends_share_same_interface(tmp_path):
    for backend in (
        get_storage_backend("local", base_dir=str(tmp_path)),
        get_storage_backend("object"),
    ):
        backend.save("reports/r1.txt", b"hello report")
        assert backend.exists("reports/r1.txt") is True
        assert backend.read("reports/r1.txt") == b"hello report"
        assert backend.delete("reports/r1.txt") is True
        assert backend.exists("reports/r1.txt") is False
