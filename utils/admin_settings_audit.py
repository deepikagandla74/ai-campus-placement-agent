"""
Administrator Setting Change Audit Log (utils/admin_settings_audit.py)
======================================================================
Records who changed an application setting, when it happened, and which
setting changed, while never storing secret values, passwords, or keys (#1293).
"""

from datetime import datetime, timezone
from typing import Any, Dict, List

SENSITIVE_KEYWORDS = ("key", "secret", "password", "token", "credential", "smtp_pass")

_AUDIT_ENTRIES: List[Dict[str, Any]] = []


def is_sensitive_setting(setting_name: str) -> bool:
    low = (setting_name or "").lower()
    return any(kw in low for kw in SENSITIVE_KEYWORDS)


def record_setting_change(
    admin_id: str,
    setting_name: str,
    old_value: Any = None,
    new_value: Any = None,
) -> Dict[str, Any]:
    """
    Logs an administrator setting change without ever storing secret values.
    """
    sensitive = is_sensitive_setting(setting_name)
    entry = {
        "admin_id": admin_id,
        "setting_name": setting_name,
        "changed_at": datetime.now(timezone.utc).isoformat(),
        "is_sensitive": sensitive,
        "old_value_summary": "[REDACTED]" if sensitive else str(old_value),
        "new_value_summary": "[REDACTED]" if sensitive else str(new_value),
    }
    _AUDIT_ENTRIES.append(entry)
    return {"success": True, "entry": entry}


def get_setting_audit_log() -> List[Dict[str, Any]]:
    return list(_AUDIT_ENTRIES)
