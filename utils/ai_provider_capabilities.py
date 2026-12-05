"""
AI Provider Capability Registry (utils/ai_provider_capabilities.py)
===================================================================
Centralizes supported features (streaming, structured JSON outputs, local
processing) per AI provider so the app checks capabilities before sending
requests and explains unsupported features clearly (#1312).
"""

from typing import Any, Dict

PROVIDER_CAPABILITIES: Dict[str, Dict[str, Any]] = {
    "gemini": {
        "display_name": "Google Gemini",
        "supports_streaming": True,
        "supports_structured_output": True,
        "supports_local_processing": False,
    },
    "openai": {
        "display_name": "OpenAI",
        "supports_streaming": True,
        "supports_structured_output": True,
        "supports_local_processing": False,
    },
    "ollama": {
        "display_name": "Ollama (Local)",
        "supports_streaming": True,
        "supports_structured_output": False,
        "supports_local_processing": True,
    },
}


def check_provider_capability(provider: str, feature: str) -> Dict[str, Any]:
    key = (provider or "").strip().lower()
    caps = PROVIDER_CAPABILITIES.get(key)
    if not caps:
        return {
            "supported": False,
            "reason": f"Unknown AI provider '{provider}'.",
        }
    cap_key = f"supports_{feature}"
    supported = bool(caps.get(cap_key, False))
    return {
        "provider": key,
        "display_name": caps["display_name"],
        "feature": feature,
        "supported": supported,
        "message": (
            f"{caps['display_name']} supports {feature}."
            if supported
            else f"{caps['display_name']} does not support {feature}."
        ),
    }
