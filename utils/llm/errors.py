"""
Canonical AI Exception Hierarchy, Secret Scrubbing, and Unified Provider Error Mapping (#983).

Keeps all provider-specific errors (Google GenAI SDK errors, OpenAI-compatible HTTP
errors, socket/network timeouts, malformed outputs) mapped onto one consistent set of
application exceptions so callers and routes never depend on vendor SDK types.
"""

from __future__ import annotations

import logging
import os
import re
import socket
import urllib.error
from typing import Any, Optional

import config

logger = logging.getLogger(__name__)

# ==============================================================================
# Sensitive Information & API Key Scrubbing (#497, #983)
# ==============================================================================

GOOGLE_API_KEY_PATTERN = re.compile(r"\bAIza[0-9A-Za-z\-_]{25,}\b")
OPENAI_API_KEY_PATTERN = re.compile(r"\bsk-(?:proj-)?[0-9A-Za-z\-_]{20,}\b")
URL_API_KEY_PATTERN = re.compile(r"([?&](?:key|api_key|token)=)[^&\s'\"]+", re.IGNORECASE)
HEADER_API_KEY_PATTERN = re.compile(
    r"(?i)(?:x-goog-api-key|authorization|bearer)\s*[:=]?\s*['\"]?([A-Za-z0-9_\-\.]{16,})['\"]?"
)
ASSIGNED_API_KEY_PATTERN = re.compile(
    r"(?i)(?:api[_-]?key|secret[_-]?key|access[_-]?token)\s*[:=]\s*['\"]?([A-Za-z0-9_\-]{16,})['\"]?"
)

_PLACEHOLDER_KEYS = {
    "YOUR_GEMINI_API_KEY_HERE",
    "your_gemini_api_key_here",
    "YOUR_OPENAI_API_KEY_HERE",
    "your_openai_api_key_here",
}


def scrub_api_key(val: Any) -> Any:
    """
    Scans and scrubs provider API keys, query parameters, auth headers, and
    configured credentials from strings, dicts, lists, or exceptions (#497, #983).
    """
    if val is None:
        return ""
    if isinstance(val, Exception):
        val = str(val)
    if isinstance(val, str):
        cleaned = val
        try:
            from utils.prompt_security import redact_sensitive_information

            cleaned = redact_sensitive_information(cleaned)
        except Exception:
            pass

        cleaned = GOOGLE_API_KEY_PATTERN.sub("[REDACTED_SECRET]", cleaned)
        cleaned = OPENAI_API_KEY_PATTERN.sub("[REDACTED_SECRET]", cleaned)
        cleaned = URL_API_KEY_PATTERN.sub(r"\g<1>[REDACTED_SECRET]", cleaned)
        cleaned = HEADER_API_KEY_PATTERN.sub("[REDACTED_SECRET]", cleaned)
        cleaned = ASSIGNED_API_KEY_PATTERN.sub("[REDACTED_SECRET]", cleaned)

        known_secrets = [
            getattr(config, "GEMINI_API_KEY", ""),
            os.getenv("GEMINI_API_KEY", ""),
            getattr(config, "OPENAI_API_KEY", ""),
            os.getenv("OPENAI_API_KEY", ""),
            getattr(config, "LLM_API_KEY", ""),
            os.getenv("LLM_API_KEY", ""),
        ]
        for secret in known_secrets:
            if secret and len(secret) >= 8 and secret not in _PLACEHOLDER_KEYS:
                cleaned = cleaned.replace(secret, "[REDACTED_SECRET]")

        return cleaned
    if isinstance(val, dict):
        return {k: scrub_api_key(v) for k, v in val.items()}
    if isinstance(val, list):
        return [scrub_api_key(item) for item in val]
    if isinstance(val, tuple):
        return tuple(scrub_api_key(item) for item in val)
    return val


class _AISecretScrubFilter(logging.Filter):
    """Logging filter ensuring logger output never exposes API keys or credentials."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            record.msg = scrub_api_key(record.msg)
            if record.args:
                if isinstance(record.args, dict):
                    record.args = {k: scrub_api_key(v) for k, v in record.args.items()}
                elif isinstance(record.args, (list, tuple)):
                    record.args = tuple(scrub_api_key(a) for a in record.args)
            if record.exc_text:
                record.exc_text = scrub_api_key(record.exc_text)
        except Exception:
            pass
        return True


# ==============================================================================
# Custom AI Exception Hierarchy (#80, #497, #983)
# ==============================================================================

class AIAnalysisError(Exception):
    """Base exception for all AI analysis processing failures."""

    def __init__(
        self,
        message: str,
        user_friendly_message: Optional[str] = None,
        retryable: bool = False,
    ):
        clean_message = scrub_api_key(message)
        clean_user_message = scrub_api_key(user_friendly_message) if user_friendly_message else None

        super().__init__(clean_message)
        self.message = clean_message
        self.user_friendly_message = clean_user_message or (
            "We encountered an issue while communicating with the AI mentor. "
            "Please try again in a few moments."
        )
        self.retryable = retryable


class AIRateLimitError(AIAnalysisError):
    """Raised when the AI model provider returns HTTP 429 or quota exceeded."""

    def __init__(
        self,
        message: str = "Rate limit exceeded",
        user_friendly_message: Optional[str] = None,
    ):
        super().__init__(
            message=message,
            user_friendly_message=user_friendly_message
            or (
                "The AI service is busy, please try again in a minute. "
                "Your API quota limit has been reached or the service is receiving high traffic."
            ),
            retryable=True,
        )


RETRYABLE_HTTP_STATUS_CODES = frozenset({429, 500, 503})


class AINetworkError(AIAnalysisError):
    """Raised when network connectivity, DNS, or socket connection to the AI provider fails."""

    def __init__(
        self,
        message: str = "Network connection failed",
        user_friendly_message: Optional[str] = None,
        retryable: bool = True,
    ):
        super().__init__(
            message=message,
            user_friendly_message=user_friendly_message
            or (
                "Unable to connect to the AI service due to a network connection issue. "
                "The AI service is busy, please try again in a minute."
            ),
            retryable=retryable,
        )


class AITimeoutError(AINetworkError):
    """Raised when an AI request times out or takes too long to respond (#497)."""

    def __init__(
        self,
        message: str = "AI request timed out",
        user_friendly_message: Optional[str] = None,
        retryable: bool = True,
    ):
        super().__init__(
            message=message,
            user_friendly_message=user_friendly_message
            or (
                "The AI service is busy and took too long to respond. "
                "Network timeout while connecting to AI service. Please check your connection and retry in a minute."
            ),
            retryable=retryable,
        )


class AIAuthError(AIAnalysisError):
    """Raised when provider API credentials are invalid, missing, or unauthorized."""

    def __init__(
        self,
        message: str = "Authentication failed",
        user_friendly_message: Optional[str] = None,
    ):
        super().__init__(
            message=message,
            user_friendly_message=user_friendly_message
            or (
                "Gemini API authentication failed. Please verify that your GEMINI_API_KEY is properly "
                "configured with valid permissions in your environment."
            ),
            retryable=False,
        )


class AIResponseFormatError(AIAnalysisError):
    """Raised when the AI output cannot be parsed into the expected structured JSON format."""

    def __init__(
        self,
        message: str = "Malformed or incomplete AI JSON response",
        user_friendly_message: Optional[str] = None,
    ):
        super().__init__(
            message=message,
            user_friendly_message=user_friendly_message
            or (
                "The AI analysis response was incomplete or formatted unexpectedly. "
                "Our fault-tolerant recovery agent has attempted a repair. If the issue persists, "
                "please try submitting again."
            ),
            retryable=False,
        )


class AIServiceUnavailableError(AIAnalysisError):
    """Raised when the AI provider returns 500, 503, or overload errors."""

    def __init__(
        self,
        message: str = "AI service temporarily unavailable",
        user_friendly_message: Optional[str] = None,
        retryable: bool = True,
    ):
        super().__init__(
            message=message,
            user_friendly_message=user_friendly_message
            or (
                "The AI service is busy, please try again in a minute. "
                "The service is temporarily experiencing downtime or service maintenance."
            ),
            retryable=retryable,
        )


class AIBadRequestError(AIAnalysisError):
    """Raised when the AI service returns HTTP 400 Bad Request or invalid argument (permanent)."""

    def __init__(
        self,
        message: str = "Bad request sent to AI service",
        user_friendly_message: Optional[str] = None,
    ):
        super().__init__(
            message=message,
            user_friendly_message=user_friendly_message
            or "The request to the AI service was invalid. Please check your inputs and try again.",
            retryable=False,
        )


def format_ai_error_for_user(exc: Exception) -> str:
    """
    Translates raw exceptions into friendly, actionable user messages for flash alerts.
    Guarantees that raw exceptions, internal traces, or API keys are never exposed to the user.
    """
    if isinstance(exc, AIAnalysisError):
        safe_msg = scrub_api_key(exc.user_friendly_message)
        if "traceback" in safe_msg.lower():
            return "The AI service encountered a temporary error. Please try again in a minute."
        return safe_msg

    err_str = scrub_api_key(str(exc)).lower()
    if "rate limit" in err_str or "quota" in err_str or "429" in err_str or "resource_exhausted" in err_str:
        msg = (
            "The AI service is busy, please try again in a minute. "
            "API quota or rate limit exceeded. Please wait a few moments and try your analysis again."
        )
    elif "api key" in err_str or "unauthorized" in err_str or "forbidden" in err_str or "permission" in err_str:
        msg = (
            "AI Authentication issue: Invalid or missing GEMINI_API_KEY. Please verify your API key in settings."
        )
    elif "503" in err_str or "500" in err_str or "unavailable" in err_str or "overloaded" in err_str:
        msg = "The AI service is busy, please try again in a minute."
    elif "timeout" in err_str or "connection" in err_str or "timed out" in err_str or "network" in err_str or "deadline" in err_str:
        msg = (
            "The AI service is busy, please try again in a minute. "
            "Network timeout while connecting to AI service. Please check your connection and retry in a minute."
        )
    elif "json" in err_str or "parse" in err_str:
        msg = "The AI generated an incomplete response. Please try submitting again with more resume details."
    else:
        msg = "The AI service is busy, please try again in a minute."

    return scrub_api_key(msg)


def _classify_http_status(code: Optional[int], msg: str, provider_label: str = "AI provider") -> Optional[AIAnalysisError]:
    """Maps an HTTP status code + error text into the canonical application error hierarchy."""
    msg_lower = (msg or "").lower()
    explicit_retryable = True if code is None else (code in RETRYABLE_HTTP_STATUS_CODES)

    if code in (408, 504) or (code is None and ("504" in msg or "deadline_exceeded" in msg_lower or "timed out" in msg_lower or "timeout" in msg_lower)):
        return AITimeoutError(
            f"{provider_label} timeout: {msg}",
            retryable=(code in RETRYABLE_HTTP_STATUS_CODES) if code is not None else ("504" not in msg),
        )

    if code == 429 or (code is None and ("429" in msg or "resource_exhausted" in msg_lower or "quota" in msg_lower or "rate limit" in msg_lower)):
        return AIRateLimitError(f"{provider_label} quota exceeded: {msg}")

    if (
        code in (401, 403)
        or (
            code is None
            and (
                "401" in msg
                or "403" in msg
                or ("invalid_argument" in msg_lower and "key" in msg_lower)
                or "permission_denied" in msg_lower
                or "unauthenticated" in msg_lower
                or "unauthorized" in msg_lower
                or "invalid_api_key" in msg_lower
                or "api key not valid" in msg_lower
                or "api_key_invalid" in msg_lower
            )
        )
    ):
        return AIAuthError(f"{provider_label} authentication failed: {msg}")

    if (
        code in (500, 502, 503, 529)
        or (
            code is None
            and (
                any(c in msg for c in ("500", "503"))
                or "unavailable" in msg_lower
                or "overloaded" in msg_lower
                or "internal error" in msg_lower
            )
        )
    ):
        return AIServiceUnavailableError(
            f"{provider_label} temporarily unavailable: {msg}",
            retryable=explicit_retryable,
        )

    if code in (400, 404, 422) or (code is None and ("invalid_argument" in msg_lower or "bad request" in msg_lower)):
        return AIBadRequestError(f"{provider_label} Bad Request: {msg}")

    if code is not None:
        return AIAnalysisError(
            f"{provider_label} HTTP {code} error: {msg}",
            user_friendly_message="The AI service returned an unexpected error. Please try again later.",
            retryable=(code in RETRYABLE_HTTP_STATUS_CODES),
        )

    return None


def classify_provider_error(exc: Exception, provider_name: Optional[str] = None) -> AIAnalysisError:
    """
    Translates any provider/SDK/HTTP/network exception into canonical AIAnalysisError subclasses.
    Differentiates transient errors (HTTP 429, 500, 503, socket timeouts, connection errors)
    from permanent errors (400, 401, 403, 404, 502, 504, malformed format).
    """
    if isinstance(exc, AIAnalysisError):
        return exc

    provider_label = provider_name or "AI provider"
    clean_exc_str = scrub_api_key(str(exc))
    exc_type_name = type(exc).__name__.lower()
    exc_module = getattr(type(exc), "__module__", "").lower()

    status_code = getattr(exc, "code", None)
    if status_code is None:
        status_code = getattr(exc, "status_code", None)

    is_google_api_error = False
    try:
        from google.genai.errors import APIError

        is_google_api_error = isinstance(exc, APIError)
    except Exception:
        is_google_api_error = False

    # 1. Explicit HTTP Errors (only 429, 500, 503 are retryable)
    if isinstance(exc, urllib.error.HTTPError):
        body = ""
        try:
            raw_body = exc.read()
            if isinstance(raw_body, bytes):
                body = scrub_api_key(raw_body.decode("utf-8", errors="ignore"))
        except Exception:
            body = ""
        combined = f"HTTP {exc.code}: {clean_exc_str}" + (f" ({body[:300]})" if body else "")
        mapped = _classify_http_status(exc.code, combined, provider_label=provider_label)
        return mapped or AIAnalysisError(f"{provider_label} HTTP error: {combined}", retryable=False)

    if is_google_api_error or status_code is not None:
        label = "Gemini API" if is_google_api_error else provider_label
        mapped = _classify_http_status(status_code, clean_exc_str, provider_label=label)
        if mapped is not None:
            return mapped
        return AIAnalysisError(f"{label} Error: {clean_exc_str}", retryable=False)

    # 2. Timeouts & Network Socket Failures (Transient)
    if (
        isinstance(exc, (socket.timeout, TimeoutError))
        or "timeout" in exc_type_name
        or "timeout" in exc_module
        or "deadline" in clean_exc_str.lower()
        or "timed out" in clean_exc_str.lower()
    ):
        return AITimeoutError(f"Network timeout contacting {provider_label}: {clean_exc_str}")

    if isinstance(exc, urllib.error.URLError):
        reason_str = scrub_api_key(str(getattr(exc, "reason", exc)))
        if "timed out" in reason_str.lower() or "timeout" in reason_str.lower():
            return AITimeoutError(f"Network timeout contacting {provider_label}: {reason_str}")
        return AINetworkError(f"Network connection failed contacting {provider_label}: {reason_str}")

    if isinstance(exc, (ConnectionError, ConnectionResetError, BrokenPipeError)):
        return AINetworkError(f"Network connection failed contacting {provider_label}: {clean_exc_str}")

    # 4. String-based fallback classification
    err_str = clean_exc_str.lower()
    mapped_from_str = _classify_http_status(None, clean_exc_str, provider_label=provider_label)
    if mapped_from_str is not None:
        return mapped_from_str

    if "connection" in err_str or "dns" in err_str or "network" in err_str:
        return AINetworkError(f"Network error communicating with {provider_label}: {clean_exc_str}")

    return AIAnalysisError(f"Unexpected AI processing error: {clean_exc_str}", retryable=False)


def classify_gemini_error(exc: Exception) -> AIAnalysisError:
    """Backward-compatible alias mapping raw SDK/system exceptions for Gemini callers."""
    return classify_provider_error(exc, provider_name="Gemini API")


def is_transient_error(exc: Exception) -> bool:
    """
    Determines whether an exception is transient (429, 500, 502, 503, timeouts, network errors)
    and should be retried automatically with exponential backoff.
    """
    classified = classify_provider_error(exc)
    return bool(classified.retryable)
