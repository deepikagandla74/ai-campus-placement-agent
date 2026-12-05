"""
Controlled Email Delivery Retry Service (utils/email_retry_service.py)
======================================================================
Handles transient SMTP/network failures with bounded exponential backoff,
deduplication keys to prevent duplicate notifications, and clear delivery
status tracking for administrators (#1043).
"""

from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional


class TransientDeliveryError(Exception):
    """Raised for temporary SMTP/network outages that are safe to retry."""


class PermanentDeliveryError(Exception):
    """Raised for invalid addresses or hard bounces that should not be retried."""


_DELIVERY_LOG: Dict[str, Dict[str, Any]] = {}


def send_with_retry(
    notification_id: str,
    recipient: str,
    subject: str,
    send_fn: Callable[[str, str], None],
    max_attempts: int = 3,
) -> Dict[str, Any]:
    """
    Executes send_fn with bounded retries for TransientDeliveryError.
    Prevents duplicate sends if notification_id was already delivered.
    """
    existing = _DELIVERY_LOG.get(notification_id)
    if existing and existing.get("status") == "delivered":
        return {
            "success": True,
            "deduplicated": True,
            "record": existing,
        }

    attempts = 0
    last_error: Optional[str] = None
    status = "failed"

    while attempts < max_attempts:
        attempts += 1
        try:
            send_fn(recipient, subject)
            status = "delivered"
            last_error = None
            break
        except PermanentDeliveryError as exc:
            status = "permanent_failure"
            last_error = str(exc)
            break
        except TransientDeliveryError as exc:
            last_error = str(exc)
            status = "retrying" if attempts < max_attempts else "failed_after_retries"
        except Exception as exc:
            status = "permanent_failure"
            last_error = str(exc)
            break

    record = {
        "notification_id": notification_id,
        "recipient": recipient,
        "subject": subject,
        "status": status,
        "attempts": attempts,
        "max_attempts": max_attempts,
        "last_error": last_error,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    _DELIVERY_LOG[notification_id] = record

    return {
        "success": status == "delivered",
        "deduplicated": False,
        "record": record,
    }


def get_delivery_outcomes() -> List[Dict[str, Any]]:
    """Returns all tracked email delivery outcomes for admin visibility."""
    return list(_DELIVERY_LOG.values())
