"""
Tests for administrator setting change audit log (Issue #1293).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.admin_settings_audit import get_setting_audit_log, record_setting_change


def test_secret_values_never_stored_in_audit_log():
    res = record_setting_change(
        admin_id="admin_1",
        setting_name="GEMINI_API_KEY",
        old_value="old-secret-123",
        new_value="new-secret-456",
    )
    entry = res["entry"]
    assert entry["admin_id"] == "admin_1"
    assert entry["setting_name"] == "GEMINI_API_KEY"
    assert entry["old_value_summary"] == "[REDACTED]"
    assert entry["new_value_summary"] == "[REDACTED]"
    assert "new-secret-456" not in str(get_setting_audit_log())


def test_non_sensitive_setting_records_values():
    res = record_setting_change(
        admin_id="admin_2",
        setting_name="MAX_UPLOAD_MB",
        old_value=5,
        new_value=10,
    )
    assert res["entry"]["old_value_summary"] == "5"
    assert res["entry"]["new_value_summary"] == "10"
