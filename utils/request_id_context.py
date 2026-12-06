"""
Request ID Context Propagation for Background Tasks (utils/request_id_context.py)
=================================================================================
Propagates the originating web request's correlation ID into background worker
threads and formats structured log entries without exposing resume text or
private student data (#1280).
"""

import contextvars
import uuid
from typing import Any, Callable, Dict, Optional

_request_id_var: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar(
    "request_id", default=None
)


def set_current_request_id(request_id: Optional[str] = None) -> str:
    rid = request_id or f"req_{uuid.uuid4().hex[:12]}"
    _request_id_var.set(rid)
    return rid


def get_current_request_id() -> Optional[str]:
    return _request_id_var.get()


def run_with_request_id(
    request_id: str,
    fn: Callable[..., Any],
    *args: Any,
    **kwargs: Any,
) -> Any:
    """
    Executes a background task callable with `request_id` bound in ContextVar.
    """
    token = _request_id_var.set(request_id)
    try:
        return fn(*args, **kwargs)
    finally:
        _request_id_var.reset(token)


def format_background_log(task_id: str, stage: str, status: str) -> Dict[str, Any]:
    """
    Produces a privacy-safe structured log payload containing request_id,
    task_id, stage, and status (never resume text or student PII).
    """
    return {
        "request_id": get_current_request_id() or "unknown",
        "task_id": task_id,
        "stage": stage,
        "status": status,
    }
