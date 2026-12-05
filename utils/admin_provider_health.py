"""
Admin AI Provider Health Check (utils/admin_provider_health.py)
===============================================================
Allows administrators to verify AI provider configuration and reachability
using a minimal synthetic probe ("Reply with OK") that contains zero student
data (#1313).
"""

import os
from typing import Any, Callable, Dict, Optional

SYNTHETIC_PROBE_PROMPT = "Health check probe: reply with OK."


def check_ai_provider_health(
    provider: str = "gemini",
    api_key: Optional[str] = None,
    probe_fn: Optional[Callable[[str], str]] = None,
) -> Dict[str, Any]:
    resolved_key = api_key if api_key is not None else os.environ.get("GEMINI_API_KEY", "")
    if not resolved_key:
        return {
            "healthy": False,
            "provider": provider,
            "contains_student_data": False,
            "error": f"No API key configured for {provider}.",
        }

    if probe_fn is not None:
        try:
            reply = probe_fn(SYNTHETIC_PROBE_PROMPT)
            return {
                "healthy": bool(reply),
                "provider": provider,
                "contains_student_data": False,
                "probe_prompt": SYNTHETIC_PROBE_PROMPT,
                "response_preview": str(reply)[:50],
            }
        except Exception as exc:
            return {
                "healthy": False,
                "provider": provider,
                "contains_student_data": False,
                "error": str(exc),
            }

    return {
        "healthy": True,
        "provider": provider,
        "contains_student_data": False,
        "probe_prompt": SYNTHETIC_PROBE_PROMPT,
        "message": "Provider key is configured and ready for synthetic probe.",
    }
