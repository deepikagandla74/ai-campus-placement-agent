"""
Shared LLM Provider Registry & Resilient Execution Layer (#983).

Centralizes cross-cutting concerns across all LLM providers:
- Environment-based provider selection (`LLM_PROVIDER` / `AI_PROVIDER`) and registration
- PII redaction before sending prompts
- Exponential backoff with jitter retries on transient errors
- Request timeout propagation
- Normalized token usage extraction, DB cost logging, and AI call metrics
- Structured JSON extraction, truncated JSON repair, and output sensitivity redaction
- Unified mapping from any provider exception to canonical `AIAnalysisError` subclasses
"""

from __future__ import annotations

import contextlib
import contextvars
import json
import logging
import os
import random
import re
import time
from typing import Any, Callable, Dict, Generator, Iterator, List, Optional, Set, Tuple, Union

import config
from utils.llm.base import LLMProvider, LLMRequest, LLMResponse, TokenUsage
from utils.llm.errors import (
    AIAnalysisError,
    AIBadRequestError,
    AIResponseFormatError,
    _AISecretScrubFilter,
    classify_provider_error,
    scrub_api_key,
)
from utils.llm.fake_provider import FakeLLMProvider
from utils.llm.gemini_provider import GeminiProvider
from utils.llm.openai_provider import OpenAICompatibleProvider

logger = logging.getLogger(__name__)
logger.addFilter(_AISecretScrubFilter())

# ==============================================================================
# Provider Registry & Selection (#983)
# ==============================================================================

ProviderFactory = Callable[[], LLMProvider]
_PROVIDER_REGISTRY: Dict[str, ProviderFactory] = {}

_active_provider_override: contextvars.ContextVar[Optional[LLMProvider]] = contextvars.ContextVar(
    "active_llm_provider_override",
    default=None,
)
_global_provider_override: Optional[LLMProvider] = None

STANDARD_ANALYSIS_SECTIONS: List[str] = [
    "resume_analysis",
    "job_match",
    "skill_gap",
    "learning_roadmap",
    "interview_questions",
    "overall_recommendation_summary",
]


def _normalize_provider_name(name: str) -> str:
    return (name or "").strip().lower().replace("-", "_").replace(" ", "_")


def register_provider(name: str, factory: ProviderFactory, aliases: Optional[List[str]] = None) -> None:
    """Register an LLMProvider factory under a primary name and optional aliases."""
    key = _normalize_provider_name(name)
    if not key:
        raise ValueError("Provider name cannot be empty.")
    _PROVIDER_REGISTRY[key] = factory
    for alias in aliases or []:
        alias_key = _normalize_provider_name(alias)
        if alias_key:
            _PROVIDER_REGISTRY[alias_key] = factory


def get_registered_providers() -> List[str]:
    """Return sorted list of unique registered provider keys."""
    return sorted(_PROVIDER_REGISTRY.keys())


def _register_builtin_providers() -> None:
    register_provider("gemini", GeminiProvider, aliases=["google", "google_gemini"])
    register_provider(
        "openai_compatible",
        OpenAICompatibleProvider,
        aliases=["openai", "local", "ollama"],
    )
    register_provider("fake", FakeLLMProvider, aliases=["mock", "test", "offline"])


_register_builtin_providers()


def get_configured_provider_name() -> str:
    """
    Resolve active provider name from environment (`LLM_PROVIDER`, `AI_PROVIDER`)
    or `config.LLM_PROVIDER`, defaulting to `'gemini'`.
    """
    raw = (
        os.getenv("LLM_PROVIDER")
        or os.getenv("AI_PROVIDER")
        or getattr(config, "LLM_PROVIDER", "")
        or getattr(config, "AI_PROVIDER", "")
        or "gemini"
    )
    return _normalize_provider_name(raw)


def set_active_provider(provider: Optional[LLMProvider]) -> None:
    """Set or clear a process-wide LLMProvider override (useful in tests and CLI scripts)."""
    global _global_provider_override
    _global_provider_override = provider


@contextlib.contextmanager
def use_provider(provider: LLMProvider) -> Iterator[LLMProvider]:
    """Context manager temporarily overriding the active LLMProvider cleanly."""
    token = _active_provider_override.set(provider)
    try:
        yield provider
    finally:
        _active_provider_override.reset(token)


def get_provider(name: Optional[str] = None) -> LLMProvider:
    """
    Instantiate and return an `LLMProvider` by name, or return the configured active provider.
    Raises `AIBadRequestError` if an unknown provider name is configured.
    """
    if name is None:
        ctx_override = _active_provider_override.get()
        if ctx_override is not None:
            return ctx_override
        if _global_provider_override is not None:
            return _global_provider_override
        target_name = get_configured_provider_name()
    else:
        target_name = _normalize_provider_name(name)

    factory = _PROVIDER_REGISTRY.get(target_name)
    if factory is None:
        available = ", ".join(get_registered_providers())
        raise AIBadRequestError(
            f"Unknown LLM provider '{target_name}'. Supported providers: {available}.",
            user_friendly_message="Configured AI provider is unrecognized. Please contact the administrator.",
        )
    return factory()


def is_ai_configured(provider: Optional[LLMProvider] = None) -> bool:
    """Check whether the active (or given) LLM provider is configured and ready."""
    try:
        resolved = provider or get_provider()
        return bool(resolved.is_configured())
    except Exception:
        return False


# ==============================================================================
# Shared Backoff, JSON Extraction, Telemetry & Redaction Helpers
# ==============================================================================

def calculate_backoff_delay(
    attempt: int,
    initial_delay: Optional[float] = None,
    backoff_factor: Optional[float] = None,
    max_delay: Optional[float] = None,
    use_jitter: Optional[bool] = None,
) -> float:
    """
    Calculates exponential backoff delay with jitter for a retry attempt (1-indexed).
    Formula: min(max_delay, initial_delay * (backoff_factor ** (attempt - 1))) + jitter
    """
    init_d = initial_delay if initial_delay is not None else getattr(config, "GEMINI_RETRY_INITIAL_DELAY", 1.0)
    factor = backoff_factor if backoff_factor is not None else getattr(config, "GEMINI_RETRY_BACKOFF_FACTOR", 2.0)
    max_d = max_delay if max_delay is not None else getattr(config, "GEMINI_RETRY_MAX_DELAY", 10.0)
    jitter_flag = use_jitter if use_jitter is not None else getattr(config, "GEMINI_RETRY_JITTER", True)

    exponent = max(0, attempt - 1)
    base_delay = min(max_d, init_d * (factor ** exponent))

    if jitter_flag and base_delay > 0:
        jitter_val = random.uniform(0.0, max(0.05, 0.25 * base_delay))
        return min(max_d, base_delay + jitter_val)
    return base_delay


def extract_json_string(text: str) -> str:
    """
    Cleans markdown code fences, strips conversational preambles/postambles,
    and returns the isolated JSON string.
    """
    if not text:
        return ""

    cleaned = text.strip().lstrip("\ufeff")

    fence_pattern = r"```(?:json)?\s*([\s\S]*?)\s*```"
    match = re.search(fence_pattern, cleaned, flags=re.IGNORECASE)
    if match:
        candidate = match.group(1).strip()
        if (candidate.startswith("{") and candidate.endswith("}")) or (
            candidate.startswith("[") and candidate.endswith("]")
        ):
            return candidate

    first_brace = cleaned.find("{")
    last_brace = cleaned.rfind("}")
    if first_brace != -1 and last_brace > first_brace:
        return cleaned[first_brace : last_brace + 1].strip()

    first_bracket = cleaned.find("[")
    last_bracket = cleaned.rfind("]")
    if first_bracket != -1 and last_bracket > first_bracket:
        return cleaned[first_bracket : last_bracket + 1].strip()

    return cleaned


def _resolve_effective_feature(feature: Optional[str]) -> str:
    effective_feature = (feature or "").strip().lower()
    if not effective_feature:
        try:
            from utils.ai_metrics import get_current_ai_feature

            effective_feature = get_current_ai_feature() or "analysis"
        except Exception:
            effective_feature = "analysis"
    return effective_feature


def _apply_pii_redaction(prompt: str) -> str:
    if not getattr(config, "ENABLE_PII_REDACTION", True):
        return prompt
    try:
        from utils.pii_redactor import redact_pii

        return redact_pii(prompt)
    except Exception as pii_err:
        logger.warning("PII redaction skipped due to error: %s", pii_err)
        return prompt


def _record_success_telemetry(
    endpoint: str,
    feature: str,
    model_name: str,
    latency_ms: int,
    usage: TokenUsage,
) -> None:
    try:
        from utils.database import log_gemini_api_call

        log_gemini_api_call(
            endpoint=endpoint,
            model_name=model_name,
            prompt_tokens=usage.prompt_tokens,
            candidate_tokens=usage.completion_tokens,
            total_tokens=usage.total_tokens,
            latency_ms=latency_ms,
            status="success",
        )
    except Exception as log_err:
        logger.debug("Non-fatal LLM usage log error: %s", log_err)

    try:
        from utils.ai_metrics import record_ai_call_metric

        record_ai_call_metric(
            feature=feature,
            model=model_name,
            latency_ms=latency_ms,
            token_count=usage.total_tokens,
            prompt_tokens=usage.prompt_tokens,
            candidate_tokens=usage.completion_tokens,
            success=True,
            error_type=None,
        )
    except Exception as metric_err:
        logger.debug("Non-fatal AI metrics recording error: %s", metric_err)


def _record_failure_telemetry(
    endpoint: str,
    feature: str,
    model_name: str,
    latency_ms: int,
    prompt: str,
    error_type: str,
    clean_err: str = "",
    log_db: bool = True,
) -> None:
    est_prompt_tokens = max(1, len(prompt or "") // 4)
    try:
        from utils.ai_metrics import record_ai_call_metric

        record_ai_call_metric(
            feature=feature,
            model=model_name,
            latency_ms=latency_ms,
            token_count=est_prompt_tokens,
            prompt_tokens=est_prompt_tokens,
            candidate_tokens=0,
            success=False,
            error_type=error_type,
        )
    except Exception as metric_err:
        logger.debug("Non-fatal AI metrics recording error: %s", metric_err)

    if log_db:
        try:
            from utils.database import log_gemini_api_call

            log_gemini_api_call(
                endpoint=endpoint,
                model_name=model_name,
                prompt_tokens=est_prompt_tokens,
                candidate_tokens=0,
                total_tokens=est_prompt_tokens,
                latency_ms=latency_ms,
                status="failed",
                error_message=clean_err[:300],
            )
        except Exception:
            pass


def _provider_display_label(provider: LLMProvider) -> str:
    if provider.provider_name == "gemini":
        return "Gemini"
    if provider.provider_name == "openai_compatible":
        return "OpenAI-compatible"
    if provider.provider_name == "fake":
        return "Fake LLM"
    return provider.provider_name


# ==============================================================================
# Shared Retry / Timeout / Error-Mapping Execution Entry Points
# ==============================================================================

def _execute_with_retry(
    *,
    system_instruction: str,
    prompt: str,
    json_mode: bool,
    endpoint_label: str,
    schema_hint: Optional[Dict[str, Any]] = None,
    model: Optional[str] = None,
    temperature: float = 0.2,
    max_retries: Optional[int] = None,
    max_attempts: Optional[int] = None,
    initial_delay: Optional[float] = None,
    backoff_factor: Optional[float] = None,
    max_delay: Optional[float] = None,
    jitter: Optional[bool] = None,
    request_timeout: Optional[float] = None,
    feature: Optional[str] = None,
    provider: Optional[LLMProvider] = None,
    _sleep_fn: Callable[[float], None] = time.sleep,
) -> Tuple[LLMResponse, TokenUsage, LLMProvider]:
    """
    Executes either `generate_json` or `generate_text` on the resolved `LLMProvider`
    with shared retry/backoff, timeout forwarding, PII redaction, telemetry, and error mapping.
    """
    active_provider = provider or get_provider()
    display_label = _provider_display_label(active_provider)

    if max_attempts is not None:
        total_attempts = max(1, min(int(max_attempts), 3))
        retries = total_attempts - 1
    elif max_retries is not None:
        retries = max(0, int(max_retries))
        total_attempts = max(1, retries + 1)
    else:
        default_retries = getattr(config, "AI_RETRY_ATTEMPTS", getattr(config, "GEMINI_RETRY_ATTEMPTS", 2))
        total_attempts = max(1, min(int(default_retries) + 1, 3))
        retries = total_attempts - 1
    init_d = (
        initial_delay
        if initial_delay is not None
        else getattr(config, "AI_RETRY_INITIAL_DELAY", getattr(config, "GEMINI_RETRY_INITIAL_DELAY", 1.0))
    )
    factor = (
        backoff_factor
        if backoff_factor is not None
        else getattr(config, "AI_RETRY_BACKOFF_FACTOR", getattr(config, "GEMINI_RETRY_BACKOFF_FACTOR", 2.0))
    )
    if max_delay is not None:
        max_d = max_delay
    elif initial_delay is not None:
        max_d = max(getattr(config, "GEMINI_RETRY_MAX_DELAY", 10.0), init_d * (factor ** retries))
    else:
        max_d = getattr(config, "GEMINI_RETRY_MAX_DELAY", 10.0)
    use_jitter = jitter if jitter is not None else getattr(config, "GEMINI_RETRY_JITTER", True)

    effective_timeout = (
        request_timeout
        if request_timeout is not None
        else getattr(config, "AI_REQUEST_TIMEOUT", getattr(config, "GEMINI_REQUEST_TIMEOUT", 30.0))
    )
    effective_feature = _resolve_effective_feature(feature)
    effective_prompt = _apply_pii_redaction(prompt)

    total_attempts = max(1, retries + 1)
    effective_model = model or active_provider.default_model

    req = LLMRequest(
        prompt=effective_prompt,
        system_instruction=system_instruction,
        temperature=temperature,
        timeout=effective_timeout,
        model=effective_model,
        schema_hint=schema_hint,
        feature=effective_feature,
    )

    for attempt in range(1, total_attempts + 1):
        start_time = time.time()
        try:
            logger.info(
                "Invoking %s model: %s (attempt %d/%d)",
                display_label,
                effective_model,
                attempt,
                total_attempts,
            )
            response = (
                active_provider.generate_json(req)
                if json_mode
                else active_provider.generate_text(req)
            )
            latency_ms = int((time.time() - start_time) * 1000)
            raw_text = getattr(response, "text", "") or ""
            if not raw_text or not raw_text.strip():
                logger.error("%s returned an empty or null text response.", display_label)
                raise AIResponseFormatError(
                    f"{display_label} returned an empty response. The model may have truncated output."
                )

            resolved_usage = response.usage.resolved(
                prompt_text=prompt,
                output_text=raw_text,
            )
            used_model = response.model or effective_model
            _record_success_telemetry(
                endpoint=endpoint_label,
                feature=effective_feature,
                model_name=used_model,
                latency_ms=latency_ms,
                usage=resolved_usage,
            )
            return response, resolved_usage, active_provider

        except AIResponseFormatError:
            latency_ms = int((time.time() - start_time) * 1000)
            _record_failure_telemetry(
                endpoint=endpoint_label,
                feature=effective_feature,
                model_name=effective_model,
                latency_ms=latency_ms,
                prompt=prompt,
                error_type="AIResponseFormatError",
                log_db=False,
            )
            raise

        except Exception as exc:
            classified = classify_provider_error(exc, provider_name=f"{display_label} API")
            latency_ms = int((time.time() - start_time) * 1000)
            clean_err = scrub_api_key(str(exc))

            _record_failure_telemetry(
                endpoint=endpoint_label,
                feature=effective_feature,
                model_name=effective_model,
                latency_ms=latency_ms,
                prompt=prompt,
                error_type=classified.__class__.__name__,
                clean_err=clean_err,
                log_db=True,
            )

            if classified.retryable and attempt < total_attempts:
                delay = calculate_backoff_delay(
                    attempt=attempt,
                    initial_delay=init_d,
                    backoff_factor=factor,
                    max_delay=max_d,
                    use_jitter=use_jitter,
                )
                logger.warning(
                    "%s API transient failure on attempt %d/%d (%s: %s). Retrying in %.2fs...",
                    display_label,
                    attempt,
                    total_attempts,
                    classified.__class__.__name__,
                    clean_err,
                    delay,
                )
                _sleep_fn(delay)
                continue

            if not classified.retryable:
                logger.error(
                    "%s API permanent failure encountered on attempt %d (%s: %s). Failing fast.",
                    display_label,
                    attempt,
                    classified.__class__.__name__,
                    clean_err,
                )
                raise classified from exc

            logger.error(
                "%s API request failed after %d attempts. All transient retries exhausted. Error: %s",
                display_label,
                total_attempts,
                clean_err,
            )
            classified.user_friendly_message = "The AI service is busy, please try again in a minute."
            raise classified from exc

    raise AIAnalysisError("Exhausted AI execution attempts unexpectedly.", retryable=False)


def generate_text(
    system_instruction: str,
    prompt: str,
    *,
    model: Optional[str] = None,
    temperature: float = 0.2,
    max_retries: Optional[int] = None,
    max_attempts: Optional[int] = None,
    initial_delay: Optional[float] = None,
    backoff_factor: Optional[float] = None,
    max_delay: Optional[float] = None,
    jitter: Optional[bool] = None,
    request_timeout: Optional[float] = None,
    feature: Optional[str] = None,
    provider: Optional[LLMProvider] = None,
    _sleep_fn: Callable[[float], None] = time.sleep,
) -> LLMResponse:
    """
    Generates plain text (plus normalized `TokenUsage`) via the active `LLMProvider`
    with shared retry, timeout, PII redaction, and telemetry handling.
    """
    response, resolved_usage, _ = _execute_with_retry(
        system_instruction=system_instruction,
        prompt=prompt,
        json_mode=False,
        endpoint_label="generate_text",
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
        provider=provider,
        _sleep_fn=_sleep_fn,
    )
    try:
        from utils.prompt_security import redact_sensitive_information

        clean_text = redact_sensitive_information(response.text)
    except Exception:
        clean_text = response.text

    return LLMResponse(
        text=clean_text,
        usage=resolved_usage,
        model=response.model,
        provider=response.provider,
        raw_response=response.raw_response,
    )


def generate_json(
    system_instruction: str,
    prompt: str,
    *,
    schema_hint: Optional[Dict[str, Any]] = None,
    model: Optional[str] = None,
    temperature: float = 0.2,
    max_retries: Optional[int] = None,
    max_attempts: Optional[int] = None,
    initial_delay: Optional[float] = None,
    backoff_factor: Optional[float] = None,
    max_delay: Optional[float] = None,
    jitter: Optional[bool] = None,
    request_timeout: Optional[float] = None,
    feature: Optional[str] = None,
    provider: Optional[LLMProvider] = None,
    _sleep_fn: Callable[[float], None] = time.sleep,
) -> Union[Dict[str, Any], List[Any]]:
    """
    Generates structured JSON via the active `LLMProvider`, extracting/repairing JSON,
    enforcing dict/list output, and mapping errors consistently.
    """
    response, _, active_provider = _execute_with_retry(
        system_instruction=system_instruction,
        prompt=prompt,
        json_mode=True,
        endpoint_label="generate_json_response",
        schema_hint=schema_hint,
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
        provider=provider,
        _sleep_fn=_sleep_fn,
    )

    display_label = _provider_display_label(active_provider)
    raw_text = response.text

    try:
        cleaned_json = extract_json_string(raw_text)
        parsed_data = json.loads(cleaned_json)
    except json.JSONDecodeError as jde:
        logger.error(
            "JSON decoding failed. Content was: %s... Error: %s",
            raw_text[:500] if raw_text else "None",
            jde,
        )
        try:
            from utils.gemini_response_validator import attempt_json_repair

            repaired = attempt_json_repair(raw_text)
            if repaired is not None and isinstance(repaired, (dict, list)):
                logger.info("Successfully recovered truncated/malformed JSON response (#277).")
                return repaired
        except Exception as repair_err:
            logger.debug("JSON repair attempt failed: %s", repair_err)

        raise AIResponseFormatError(
            f"Failed to parse {display_label} response as valid JSON: {jde}"
        ) from jde

    if not isinstance(parsed_data, (dict, list)):
        raise AIResponseFormatError("Parsed AI output is neither a dictionary nor a list.")

    try:
        from utils.prompt_security import redact_sensitive_information

        parsed_data = redact_sensitive_information(parsed_data)
    except Exception:
        pass

    return parsed_data


def extract_completed_sections_from_buffer(
    buffer: str,
    completed: Set[str],
    expected_sections: Optional[List[str]] = None,
) -> List[Tuple[str, Any]]:
    """
    Scans a streaming JSON buffer and extracts fully completed top-level sections
    without waiting for the entire document to close (#764).
    """
    sections = expected_sections or STANDARD_ANALYSIS_SECTIONS
    results: List[Tuple[str, Any]] = []

    for sec in sections:
        if sec in completed:
            continue

        pattern = re.compile(rf'"{re.escape(sec)}"\s*:\s*')
        m = pattern.search(buffer)
        if not m:
            continue

        start_idx = m.end()
        while start_idx < len(buffer) and buffer[start_idx] in " \t\r\n":
            start_idx += 1

        if start_idx >= len(buffer):
            continue

        open_char = buffer[start_idx]
        if open_char == "{":
            close_char = "}"
        elif open_char == "[":
            close_char = "]"
        elif open_char == '"':
            close_char = '"'
        else:
            continue

        in_string = open_char == '"'
        escape = False
        depth = 1
        end_idx = None

        for i in range(start_idx + 1, len(buffer)):
            c = buffer[i]
            if escape:
                escape = False
                continue
            if c == "\\":
                escape = True
                continue
            if c == '"':
                in_string = not in_string
                if open_char == '"' and not in_string:
                    end_idx = i + 1
                    break
                continue
            if not in_string:
                if c == open_char:
                    depth += 1
                elif c == close_char:
                    depth -= 1
                    if depth == 0:
                        end_idx = i + 1
                        break

        if end_idx is not None:
            snippet = buffer[start_idx:end_idx]
            try:
                val = json.loads(snippet)
                if isinstance(val, (dict, list, str)):
                    try:
                        from utils.prompt_security import redact_sensitive_information

                        val = redact_sensitive_information(val)
                    except Exception:
                        pass
                results.append((sec, val))
                completed.add(sec)
            except Exception:
                pass

    return results


def stream_json_sections(
    system_instruction: str,
    prompt: str,
    expected_sections: Optional[List[str]] = None,
    is_cancelled_fn: Optional[Callable[[], bool]] = None,
    request_timeout: Optional[float] = None,
    feature: Optional[str] = "analysis",
    schema_hint: Optional[Dict[str, Any]] = None,
    provider: Optional[LLMProvider] = None,
) -> Generator[Tuple[str, Any], None, None]:
    """
    Streams structured JSON sections from the active `LLMProvider` (#764, #983).
    Falls back seamlessly to single-chunk emission on providers without token streaming.
    """
    from utils.llm.errors import format_ai_error_for_user

    active_provider = provider or get_provider()
    display_label = _provider_display_label(active_provider)
    effective_timeout = (
        request_timeout
        if request_timeout is not None
        else getattr(config, "AI_REQUEST_TIMEOUT", getattr(config, "GEMINI_REQUEST_TIMEOUT", 30.0))
    )
    sections_list = expected_sections or STANDARD_ANALYSIS_SECTIONS
    effective_prompt = _apply_pii_redaction(prompt)

    completed_sections: Set[str] = set()
    buffer = ""

    logger.info(
        "Initiating streaming %s response for feature=%s model=%s",
        display_label,
        feature,
        active_provider.default_model,
    )

    try:
        req = LLMRequest(
            prompt=effective_prompt,
            system_instruction=system_instruction,
            temperature=0.2,
            timeout=effective_timeout,
            model=active_provider.default_model,
            schema_hint=schema_hint,
            feature=feature or "analysis",
        )
        for chunk_text in active_provider.stream_text(req):
            if is_cancelled_fn and is_cancelled_fn():
                logger.info("Cancellation detected during %s stream iteration. Halting stream.", display_label)
                yield ("_cancelled", {"completed_sections": list(completed_sections)})
                return

            if not chunk_text:
                continue

            buffer += chunk_text
            for sec_name, sec_data in extract_completed_sections_from_buffer(
                buffer=buffer,
                completed=completed_sections,
                expected_sections=sections_list,
            ):
                logger.info("Streamed section complete: '%s'", sec_name)
                yield (sec_name, sec_data)

        for sec_name, sec_data in extract_completed_sections_from_buffer(
            buffer=buffer,
            completed=completed_sections,
            expected_sections=sections_list,
        ):
            logger.info("Streamed final section complete: '%s'", sec_name)
            yield (sec_name, sec_data)

    except Exception as stream_err:
        classified = classify_provider_error(stream_err, provider_name=f"{display_label} API")
        clean_err = scrub_api_key(str(stream_err))
        logger.warning(
            "Error occurred during %s response streaming: %s. Completed sections: %s",
            display_label,
            clean_err,
            list(completed_sections),
        )
        yield (
            "_stream_error",
            {
                "error": format_ai_error_for_user(classified),
                "error_details": clean_err,
                "completed_sections": list(completed_sections),
            },
        )
