"""
Long AI Response Handler (utils/ai_response_truncator.py)
=========================================================
Safely bounds unexpectedly long AI responses for report rendering and
downloads, appending a clear truncation notice when content exceeds limits (#1311).
"""

from typing import Any, Dict

DEFAULT_MAX_RESPONSE_CHARS = 12000


def bound_ai_response(
    text: str,
    max_chars: int = DEFAULT_MAX_RESPONSE_CHARS,
) -> Dict[str, Any]:
    raw = text or ""
    if len(raw) <= max_chars:
        return {
            "text": raw,
            "was_truncated": False,
            "original_length": len(raw),
            "notice": None,
        }

    truncated = raw[:max_chars].rstrip()
    notice = (
        f"This AI response was truncated at {max_chars} characters "
        f"(original length: {len(raw)}) to keep the page responsive."
    )
    return {
        "text": truncated + "\n\n[Truncated]",
        "was_truncated": True,
        "original_length": len(raw),
        "notice": notice,
    }
