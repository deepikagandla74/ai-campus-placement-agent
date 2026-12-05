"""
Session inactivity countdown, configurable timing, and draft-safety helpers (#1239).

Kept framework-agnostic so unit tests can verify timing calculations, countdown
formatting, warning threshold triggers, and sensitive-field filtering without
requiring Flask initialization, while Flask routes and Jinja templates consume
the same helpers.
"""

import re
import time
from typing import Any, Dict, Mapping, Optional

try:
    import config
except ImportError:
    config = None

DEFAULT_SESSION_TIMEOUT_SECONDS = 1800
DEFAULT_SESSION_WARNING_SECONDS = 120
DEFAULT_KEEPALIVE_INTERVAL_SECONDS = 60
DEFAULT_DRAFT_AUTOSAVE_MS = 400

SENSITIVE_FIELD_TYPES = frozenset({"password", "hidden", "file"})
SENSITIVE_FIELD_PATTERN = re.compile(
    r"(?:password|passwd|passcode|pwd|token|csrf|secret|otp|totp|pin|api[_-]?key|auth[_-]?code|credit|cvv|ssn)",
    re.IGNORECASE,
)


def _coerce_positive_int(raw: Any, default: int, *, minimum: int = 1) -> int:
    try:
        val = int(raw)
    except (TypeError, ValueError):
        return default
    return max(minimum, val)


def get_session_timing_config(app_config: Optional[Mapping[str, Any]] = None) -> Dict[str, int]:
    """
    Read and normalize session timeout, warning lead time, keep-alive interval,
    and client-side draft autosave cadence from app config or config.py.
    """
    source = app_config or {}

    def _get(key: str, fallback: int) -> Any:
        if key in source and source[key] is not None:
            return source[key]
        return getattr(config, key, fallback)

    timeout_seconds = _coerce_positive_int(
        _get("SESSION_TIMEOUT_SECONDS", DEFAULT_SESSION_TIMEOUT_SECONDS),
        DEFAULT_SESSION_TIMEOUT_SECONDS,
        minimum=1,
    )
    warning_seconds = _coerce_positive_int(
        _get("SESSION_WARNING_SECONDS", DEFAULT_SESSION_WARNING_SECONDS),
        DEFAULT_SESSION_WARNING_SECONDS,
        minimum=0,
    )
    if warning_seconds >= timeout_seconds:
        warning_seconds = max(0, timeout_seconds - 1)

    keepalive_interval_seconds = _coerce_positive_int(
        _get("SESSION_KEEPALIVE_INTERVAL_SECONDS", DEFAULT_KEEPALIVE_INTERVAL_SECONDS),
        DEFAULT_KEEPALIVE_INTERVAL_SECONDS,
        minimum=5,
    )
    draft_autosave_ms = _coerce_positive_int(
        _get("SESSION_DRAFT_AUTOSAVE_MS", DEFAULT_DRAFT_AUTOSAVE_MS),
        DEFAULT_DRAFT_AUTOSAVE_MS,
        minimum=50,
    )

    return {
        "timeout_seconds": timeout_seconds,
        "warning_seconds": warning_seconds,
        "keepalive_interval_seconds": keepalive_interval_seconds,
        "draft_autosave_ms": draft_autosave_ms,
    }


def format_countdown_mm_ss(remaining_seconds: int) -> str:
    """Format remaining seconds cleanly as MM:SS."""
    secs = max(0, int(remaining_seconds))
    mins, rem = divmod(secs, 60)
    return f"{mins:02d}:{rem:02d}"


def compute_session_countdown(
    last_activity: Optional[float],
    *,
    now: Optional[float] = None,
    timeout_seconds: int = DEFAULT_SESSION_TIMEOUT_SECONDS,
    warning_seconds: int = DEFAULT_SESSION_WARNING_SECONDS,
) -> Dict[str, Any]:
    """
    Compute remaining time, expiry state, and warning visibility from `last_activity`.
    """
    current_ts = float(now if now is not None else time.time())
    if last_activity is None:
        last_act_ts = current_ts
    else:
        try:
            last_act_ts = float(last_activity)
        except (TypeError, ValueError):
            last_act_ts = current_ts

    timeout = _coerce_positive_int(timeout_seconds, DEFAULT_SESSION_TIMEOUT_SECONDS, minimum=1)
    warning = _coerce_positive_int(warning_seconds, DEFAULT_SESSION_WARNING_SECONDS, minimum=0)

    inactivity_seconds = max(0, int(current_ts - last_act_ts))
    remaining_seconds = max(0, int(timeout - inactivity_seconds))
    expired = remaining_seconds <= 0
    show_warning = (not expired) and remaining_seconds <= warning

    return {
        "inactivity_seconds": inactivity_seconds,
        "remaining_seconds": remaining_seconds,
        "expired": expired,
        "warning": show_warning,
        "formatted_remaining": format_countdown_mm_ss(remaining_seconds),
    }


def is_sensitive_field_metadata(
    *,
    field_name: Optional[str] = None,
    field_id: Optional[str] = None,
    field_type: Optional[str] = None,
    autocomplete: Optional[str] = None,
    data_sensitive: Any = None,
) -> bool:
    """
    Return True when a form field must NEVER be saved to browser storage
    (passwords, tokens, CSRF fields, OTPs, secrets, file inputs, hidden inputs).
    """
    if data_sensitive in (True, "true", "1", "yes"):
        return True
    norm_type = (field_type or "").strip().lower()
    if norm_type in SENSITIVE_FIELD_TYPES:
        return True
    for candidate in (field_name, field_id, autocomplete):
        if candidate and SENSITIVE_FIELD_PATTERN.search(str(candidate)):
            return True
    return False
