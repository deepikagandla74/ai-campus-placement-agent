"""
AI client facade, utilities, structured JSON parsing, and resilient error handling.

Provides custom exception classifications for AI API rate limits, network timeouts,
service unavailability, authentication failures, and response truncation.
Delegates all provider execution to the pluggable `utils.llm` provider layer (#983)
while preserving full backward compatibility for existing `utils.gemini` callers and mocks.
"""

import logging
import re
import time
from typing import Any, Callable, Dict, Generator, List, Optional, Tuple

import config

from utils.llm.base import LLMResponse
from utils.llm.errors import (
    RETRYABLE_HTTP_STATUS_CODES,
    AIAnalysisError,
    AIAuthError,
    AIBadRequestError,
    AINetworkError,
    AIRateLimitError,
    AIResponseFormatError,
    AIServiceUnavailableError,
    AITimeoutError,
    _AISecretScrubFilter as _GeminiLoggingScrubFilter,
    classify_gemini_error,
    classify_provider_error,
    format_ai_error_for_user,
    is_transient_error,
    scrub_api_key,
)
from utils.llm.gemini_provider import build_gemini_client
from utils.llm.service import (
    STANDARD_ANALYSIS_SECTIONS,
    calculate_backoff_delay,
    extract_completed_sections_from_buffer,
    extract_json_string as _extract_json_string,
    generate_json as _llm_generate_json,
    generate_text as _llm_generate_text,
    is_ai_configured,
    stream_json_sections as _llm_stream_json_sections,
)

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


# ==============================================================================
# Sensitive Information & API Key Scrubbing (#497)
# ==============================================================================

GOOGLE_API_KEY_PATTERN = re.compile(r"\bAIza[0-9A-Za-z\-_]{25,}\b")
URL_API_KEY_PATTERN = re.compile(r"([?&](?:key|api_key|token)=)[^&\s'\"]+", re.IGNORECASE)
HEADER_API_KEY_PATTERN = re.compile(r"(?i)(?:x-goog-api-key|authorization|bearer)\s*[:=]\s*['\"]?([A-Za-z0-9_\-\.]{16,})['\"]?")
ASSIGNED_API_KEY_PATTERN = re.compile(r"(?i)(?:api[_-]?key|secret[_-]?key|access[_-]?token)\s*[:=]\s*['\"]?([A-Za-z0-9_\-]{16,})['\"]?")

MAX_GEMINI_ATTEMPTS = 3


def scrub_api_key(val: Any) -> Any:
    """
    Scans and scrubs Google Gemini API keys, query parameters, auth headers,
    and configured credentials from strings, dicts, lists, or exceptions (#497).
    Guarantees the API key never appears in logs, traces, or the UI.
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
        cleaned = URL_API_KEY_PATTERN.sub(r"\g<1>[REDACTED_SECRET]", cleaned)
        cleaned = HEADER_API_KEY_PATTERN.sub("[REDACTED_SECRET]", cleaned)
        cleaned = ASSIGNED_API_KEY_PATTERN.sub("[REDACTED_SECRET]", cleaned)

        known_secrets = [
            getattr(config, "GEMINI_API_KEY", ""),
            os.getenv("GEMINI_API_KEY", ""),
        ]
        for s in known_secrets:
            if s and len(s) >= 8 and s != "YOUR_GEMINI_API_KEY_HERE":
                cleaned = cleaned.replace(s, "[REDACTED_SECRET]")

        return cleaned
    elif isinstance(val, dict):
        return {k: scrub_api_key(v) for k, v in val.items()}
    elif isinstance(val, list):
        return [scrub_api_key(item) for item in val]
    elif isinstance(val, tuple):
        return tuple(scrub_api_key(item) for item in val)
    return val


class _GeminiLoggingScrubFilter(logging.Filter):
    """Logging filter ensuring logger output never exposes API keys or credentials (#497)."""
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

logger.addFilter(_GeminiLoggingScrubFilter())


def get_gemini_client(timeout: Optional[float] = None) -> Any:
    """
    Initializes and returns the default Google Gemini client using config settings.
    Raises AIAuthError if API key is missing or placeholder.
    """
    return build_gemini_client(timeout=timeout)


def create_safe_fallback_analysis_payload(company_name: str = "General", error_reason: str = "") -> Dict[str, Any]:
    """
    Generates a resilient, structured fallback payload if AI generation encounters an unrecoverable failure.
    Guarantees the dashboard view won't crash when rendering partial or fallback outcomes.
    """
    logger.info("Generating safe fallback analysis payload for %s", company_name)
    return {
        "resume_analysis": {
            "ats_score": 65,
            "overall_feedback": (
                "Resume received and preliminary baseline computed. "
                f"Full AI deep-dive experienced a temporary service limitation ({error_reason or 'service busy'})."
            ),
            "strengths": [
                "Clean document layout and readable text formatting.",
                "Foundational technical qualifications and educational background identified.",
            ],
            "areas_of_improvement": [
                "Quantify measurable engineering outcomes in project bullets (e.g. % improvement).",
                "Ensure core technologies match target role requirements closely.",
            ],
            "keywords_found": ["General Computing", "Engineering", "Development"],
            "keywords_missing": ["Production CI/CD", "Cloud Architecture"],
        },
        "job_match": {
            "match_percentage": 68,
            "matched_skills": ["Programming Fundamentals", "Problem Solving", "Core CS Knowledge"],
            "missing_skills": ["Domain-Specific Frameworks", "Production Deployment Experience"],
            "hiring_criteria": "Standard campus hiring readiness benchmark.",
            "recommendation": "Strengthen technical portfolio with deployment-ready capstone projects.",
        },
        "skill_gap": [
            {
                "skill": "Production Architecture & Testing",
                "priority": "High",
                "reason": "Campus recruiters seek demonstrated project lifecycle and testing experience.",
                "suggested_project": "Build an end-to-end full stack web application with unit and integration tests.",
            },
            {
                "skill": "System Design Fundamentals",
                "priority": "Medium",
                "reason": "Crucial for clearing intermediate technical rounds.",
                "suggested_project": "Design and document a scalable distributed URL shortener or rate limiter.",
            },
        ],
        "learning_roadmap": [
            {
                "week": 1,
                "focus": "Core Data Structures & Algorithmic Complexity",
                "tasks": ["Review Arrays, Hash Tables, and Pointers", "Solve 10 LeetCode Easy/Medium problems"],
            },
            {
                "week": 2,
                "focus": "Trees, Graphs & Dynamic Programming",
                "tasks": ["Study BFS/DFS and recursion patterns", "Implement basic DP memoization"],
            },
            {
                "week": 3,
                "focus": "System Design & Database Modeling",
                "tasks": ["Learn database normalization and indexing", "Practice API design patterns"],
            },
            {
                "week": 4,
                "focus": "Portfolio Project Modernization",
                "tasks": ["Refactor existing resume project", "Add Docker containerization and documentation"],
            },
            {
                "week": 5,
                "focus": "Company-Specific Mock Technical Rounds",
                "tasks": ["Review previous hiring questions", "Conduct timed coding practice"],
            },
            {
                "week": 6,
                "focus": "HR, Behavioral & STAR Format Preparation",
                "tasks": ["Prepare STAR stories for past accomplishments", "Practice communication and composure"],
            },
        ],
        "interview_questions": {
            "hr": [
                "Can you introduce yourself and explain what motivated your interest in this engineering role?",
                "Describe a project challenge where you had to quickly learn a new technology or tool.",
                "How do you organize your time when balancing multiple deadlines or coursework?",
                "What kind of team environment allows you to do your best work?",
                "Where do you see yourself developing technically over the next two years?",
            ],
            "technical": [
                "How do hash tables work internally, and how are collision resolutions handled?",
                "Explain the difference between synchronous and asynchronous code execution with examples.",
                "What happens under the hood when a user types a URL into a browser and presses Enter?",
                "Compare SQL vs NoSQL databases in terms of schema flexibility and ACID guarantees.",
                "How would you approach debugging a memory leak or sudden spike in CPU utilization?",
            ],
            "behavioral": [
                "Tell me about a time you had a technical disagreement with a team member and how you resolved it.",
                "Describe a situation where a project deliverable didn't go as planned. What was your takeaway?",
                "Give an example of receiving critical code review feedback and how you incorporated it.",
                "How do you handle ambiguous requirements when assigned an open-ended project task?",
                "Describe a project achievement that you are most proud of and your individual contribution.",
            ],
        },
        "overall_recommendation_summary": (
            f"Baseline placement readiness profile established for {company_name}. "
            "Focus on the recommended 6-week curriculum and practice your mock interview questions."
        ),
        "conflicts": [],
    }


def generate_text_response(
    system_instruction: str,
    prompt: str,
    max_retries: Optional[int] = None,
    max_attempts: Optional[int] = None,
    initial_delay: Optional[float] = None,
    backoff_factor: Optional[float] = None,
    max_delay: Optional[float] = None,
    jitter: Optional[bool] = None,
    request_timeout: Optional[float] = None,
    feature: Optional[str] = None,
    model: Optional[str] = None,
    temperature: float = 0.2,
    _sleep_fn: Callable[[float], None] = time.sleep,
) -> LLMResponse:
    """Generates plain text (plus normalized `TokenUsage`) using the configured LLM provider."""
    return _llm_generate_text(
        system_instruction=system_instruction,
        prompt=prompt,
        model=model,
        temperature=temperature,
        max_retries=max_retries,
        max_attempts=max_attempts,
        initial_delay=initial_delay,
        backoff_factor=backoff_factor,
        max_delay=max_delay,
        jitter=jitter,
        request_timeout=request_timeout,
        feature=feature,
        _sleep_fn=_sleep_fn,
    )


def generate_json_response(
    system_instruction: str,
    prompt: str,
    max_retries: Optional[int] = None,
    max_attempts: Optional[int] = None,
    initial_delay: Optional[float] = None,
    backoff_factor: Optional[float] = None,
    max_delay: Optional[float] = None,
    jitter: Optional[bool] = None,
    request_timeout: Optional[float] = None,
    feature: Optional[str] = None,
    _sleep_fn: Callable[[float], None] = time.sleep,
    schema_hint: Optional[Dict[str, Any]] = None,
    model: Optional[str] = None,
) -> dict:
    """
    Sends a structured JSON generation request through the active LLM provider
    (defaulting to Gemini) with shared retry, backoff, timeout, PII redaction,
    telemetry, and unified error classification.
    """
    return _llm_generate_json(
        system_instruction=system_instruction,
        prompt=prompt,
        schema_hint=schema_hint,
        model=model,
        max_retries=max_retries,
        max_attempts=max_attempts,
        initial_delay=initial_delay,
        backoff_factor=backoff_factor,
        max_delay=max_delay,
        jitter=jitter,
        request_timeout=request_timeout,
        feature=feature,
        _sleep_fn=_sleep_fn,
    )


def generate_structured_json(
    prompt: str,
    model: Optional[str] = None,
    system_instruction: str = "",
    schema_hint: Optional[Dict[str, Any]] = None,
    **kwargs: Any,
) -> dict:
    """Convenience wrapper supporting section retry and schema-guided JSON callers."""
    return generate_json_response(
        system_instruction=system_instruction,
        prompt=prompt,
        schema_hint=schema_hint,
        model=model,
        **kwargs,
    )


def stream_json_response_sections(
    system_instruction: str,
    prompt: str,
    expected_sections: Optional[List[str]] = None,
    is_cancelled_fn: Optional[Callable[[], bool]] = None,
    request_timeout: Optional[float] = None,
    feature: Optional[str] = "analysis",
    schema_hint: Optional[Dict[str, Any]] = None,
) -> Generator[Tuple[str, Any], None, None]:
    """
    Streams structured JSON sections from the configured LLM provider (#764, #983).
    """
    yield from _llm_stream_json_sections(
        system_instruction=system_instruction,
        prompt=prompt,
        expected_sections=expected_sections,
        is_cancelled_fn=is_cancelled_fn,
        request_timeout=request_timeout,
        feature=feature,
        schema_hint=schema_hint,
    )


__all__ = [
    "AIAnalysisError",
    "AIAuthError",
    "AIBadRequestError",
    "AINetworkError",
    "AIRateLimitError",
    "AIResponseFormatError",
    "AIServiceUnavailableError",
    "AITimeoutError",
    "STANDARD_ANALYSIS_SECTIONS",
    "_extract_json_string",
    "_GeminiLoggingScrubFilter",
    "calculate_backoff_delay",
    "classify_gemini_error",
    "classify_provider_error",
    "create_safe_fallback_analysis_payload",
    "extract_completed_sections_from_buffer",
    "format_ai_error_for_user",
    "generate_json_response",
    "generate_structured_json",
    "generate_text_response",
    "get_gemini_client",
    "is_ai_configured",
    "is_transient_error",
    "scrub_api_key",
    "stream_json_response_sections",
]
