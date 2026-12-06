"""
Referral Log Validation, Follow-Up & JSON Import/Export Service
==============================================================
Provides deterministic validation, follow-up date evaluation, and safe
JSON export/import for student-owned referral tracking.
"""

from datetime import date
import json
from typing import Any, Dict, List, Optional, Tuple
import uuid

ALLOWED_STATUSES = ("drafted", "sent", "replied", "referred")
DEFAULT_FOLLOWUP_DAYS = 7


def validate_referral_entry(entry: Any) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    """Validate and normalize a single referral contact entry."""
    if not isinstance(entry, dict):
        return False, None, "Entry must be a JSON object."

    contact_name = str(entry.get("contact_name") or "").strip()
    relationship = str(entry.get("relationship") or "").strip()
    company = str(entry.get("company") or "").strip()
    date_contacted = str(entry.get("date_contacted") or "").strip()
    status = str(entry.get("status") or "").strip().lower()

    if not contact_name:
        return False, None, "contact_name is required."
    if not relationship:
        return False, None, "relationship is required."
    if not company:
        return False, None, "company is required."
    if not date_contacted:
        return False, None, "date_contacted is required."

    try:
        date.fromisoformat(date_contacted)
    except ValueError:
        return False, None, f"Invalid date_contacted '{date_contacted}' (expected YYYY-MM-DD)."

    if status not in ALLOWED_STATUSES:
        return False, None, f"Invalid status '{status}' (expected one of {', '.join(ALLOWED_STATUSES)})."

    normalized = {
        "id": str(entry.get("id") or f"ref_{uuid.uuid4().hex[:10]}").strip(),
        "contact_name": contact_name[:120],
        "relationship": relationship[:100],
        "company": company[:120],
        "date_contacted": date_contacted,
        "status": status,
        "notes": str(entry.get("notes") or "").strip()[:400],
    }
    return True, normalized, ""


def is_followup_due(
    entry: Dict[str, Any],
    followup_days: int = DEFAULT_FOLLOWUP_DAYS,
    today: Optional[date] = None,
) -> bool:
    """
    Return True if an entry has been 'sent' without a reply for at least
    `followup_days` days as of `today`.
    """
    if (entry.get("status") or "").lower() != "sent":
        return False
    try:
        contacted_date = date.fromisoformat(str(entry.get("date_contacted") or ""))
    except ValueError:
        return False
    ref_today = today or date.today()
    threshold = max(1, int(followup_days))
    return (ref_today - contacted_date).days >= threshold


def export_referrals_json(entries: List[Dict[str, Any]], followup_days: int = DEFAULT_FOLLOWUP_DAYS) -> str:
    """Serialize referral entries and follow-up threshold to JSON."""
    payload = {
        "schema_version": "1.0",
        "followup_days": max(1, int(followup_days)),
        "entries": entries,
    }
    return json.dumps(payload, indent=2)


def import_referrals_json(
    raw_json: str,
    existing_entries: List[Dict[str, Any]],
) -> Tuple[bool, List[Dict[str, Any]], Optional[int], str]:
    """
    Parse and validate an imported JSON payload.
    If anything is invalid, returns (False, existing_entries, None, error_message)
    without modifying existing_entries.
    """
    if not raw_json or not isinstance(raw_json, str):
        return False, list(existing_entries), None, "Import data is empty."

    try:
        parsed = json.loads(raw_json)
    except json.JSONDecodeError as exc:
        return False, list(existing_entries), None, f"Invalid JSON: {exc.msg}"

    if isinstance(parsed, dict):
        raw_entries = parsed.get("entries")
        raw_days = parsed.get("followup_days")
    elif isinstance(parsed, list):
        raw_entries = parsed
        raw_days = None
    else:
        return False, list(existing_entries), None, "JSON must be an object with 'entries' or an array."

    if not isinstance(raw_entries, list):
        return False, list(existing_entries), None, "'entries' must be a list."

    validated_entries: List[Dict[str, Any]] = []
    for idx, item in enumerate(raw_entries):
        ok, normalized, err = validate_referral_entry(item)
        if not ok or normalized is None:
            return False, list(existing_entries), None, f"Entry #{idx + 1} invalid: {err}"
        validated_entries.append(normalized)

    imported_days: Optional[int] = None
    if raw_days is not None:
        try:
            imported_days = max(1, int(raw_days))
        except (ValueError, TypeError):
            return False, list(existing_entries), None, "followup_days must be a positive integer."

    return True, validated_entries, imported_days, ""
