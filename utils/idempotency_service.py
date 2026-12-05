"""
Idempotency Key Service for Analysis Creation Requests (utils/idempotency_service.py)
=====================================================================================
Recognizes retried analysis creation requests via a unique client-supplied
idempotency key and returns the original task status or result instead of
starting a duplicate analysis (#1188).
"""

import threading
import time
from typing import Any, Callable, Dict, Optional

_LOCK = threading.Lock()
_IDEMPOTENCY_STORE: Dict[str, Dict[str, Any]] = {}


def execute_idempotent_analysis(
    idempotency_key: str,
    student_id: str,
    create_fn: Callable[[], Dict[str, Any]],
    ttl_seconds: int = 3600,
) -> Dict[str, Any]:
    """
    Executes create_fn once per (student_id, idempotency_key) within ttl_seconds.
    Subsequent calls with the same key return the stored response with is_replay=True.
    """
    if not idempotency_key or not idempotency_key.strip():
        result = create_fn()
        return {"success": True, "is_replay": False, "result": result}

    scoped_key = f"{student_id}:{idempotency_key.strip()}"
    now = time.time()

    with _LOCK:
        existing = _IDEMPOTENCY_STORE.get(scoped_key)
        if existing and (now - existing["created_at"]) < ttl_seconds:
            return {
                "success": True,
                "is_replay": True,
                "idempotency_key": idempotency_key,
                "result": existing["result"],
            }

    result = create_fn()

    with _LOCK:
        _IDEMPOTENCY_STORE[scoped_key] = {
            "created_at": now,
            "result": result,
        }

    return {
        "success": True,
        "is_replay": False,
        "idempotency_key": idempotency_key,
        "result": result,
    }


def clear_idempotency_store() -> None:
    with _LOCK:
        _IDEMPOTENCY_STORE.clear()
