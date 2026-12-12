import contextvars
import logging
import os
import re
import sys
import uuid
from typing import Any, Optional

try:
    from flask import Flask, g, has_request_context, request, session
    _HAS_FLASK = True
except ImportError:  # pragma: no cover - allow non-Flask usage/testing
    Flask = Any  # type: ignore[misc,assignment]
    g = None
    request = None
    session = {}
    _HAS_FLASK = False

    def has_request_context() -> bool:
        return False

# Context variables so background/agent calls inherit request_id & session_id seamlessly
_request_id_ctx: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")
_session_id_ctx: contextvars.ContextVar[str] = contextvars.ContextVar("session_id", default="-")
_analysis_id_ctx: contextvars.ContextVar[str] = contextvars.ContextVar("analysis_id", default="-")

# Regex patterns for redacting PII & secrets from every log message and arg
EMAIL_REGEX = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
PHONE_REGEX = re.compile(
    r"(?<!\w)(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{2,4}\)?[\s.-]?)?\d{3,5}[\s.-]?\d{4}(?!\w)"
)
API_KEY_REGEX = re.compile(
    r"(AIza[0-9A-Za-z\-_]{20,}|sk-(?:proj-)?[A-Za-z0-9\-_]{16,}|ghp_[A-Za-z0-9]{20,}|Bearer\s+[A-Za-z0-9\-._~+/]+=*|"
    r"(?:api[_-]?key|secret|token|password|passwd)\s*[=:]\s*['\"]?[^\s,'\";]+['\"]?)",
    re.IGNORECASE,
)

# Markers indicating accidental resume content leaked into a log string
RESUME_LEAK_MARKERS = re.compile(
    r"(resume_text\s*[=:]|Candidate Resume Text\s*:|WORK EXPERIENCE\s*\n|EDUCATION\s*\n.*GPA|B\.E\.|B\.Tech)",
    re.IGNORECASE,
)


def redact_sensitive_text(message: Any) -> str:
    """
    Redacts emails, phone numbers, API keys/tokens, and suppresses any string
    resembling raw resume text before it can be emitted to stdout/stderr or files.
    """
    if message is None:
        return ""
    text = str(message)

    if RESUME_LEAK_MARKERS.search(text) and len(text) > 160:
        return "[REDACTED_RESUME_CONTENT]"

    text = API_KEY_REGEX.sub("[REDACTED_API_KEY]", text)
    text = EMAIL_REGEX.sub("[REDACTED_EMAIL]", text)
    text = PHONE_REGEX.sub("[REDACTED_PHONE]", text)
    return text


def bind_log_context(
    request_id: Optional[str] = None,
    session_id: Optional[str] = None,
    analysis_id: Optional[str] = None,
) -> None:
    if request_id is not None:
        _request_id_ctx.set(request_id)
    if session_id is not None:
        _session_id_ctx.set(session_id)
    if analysis_id is not None:
        _analysis_id_ctx.set(analysis_id)


def clear_log_context() -> None:
    _request_id_ctx.set("-")
    _session_id_ctx.set("-")
    _analysis_id_ctx.set("-")


def _resolve_active_ids() -> tuple[str, str, str]:
    req_id = _request_id_ctx.get()
    sess_id = _session_id_ctx.get()
    ana_id = _analysis_id_ctx.get()

    if has_request_context():
        req_id = getattr(g, "request_id", None) or req_id
        ana_id = getattr(g, "analysis_id", None) or ana_id
        try:
            sess_id = session.get("user_id") or session.get("_id") or sess_id
        except RuntimeError:
            pass

    if not req_id or req_id == "-":
        try:
            from utils.logger_config import _CURRENT_REQUEST_ID
            fallback_req_id = _CURRENT_REQUEST_ID.get()
            if fallback_req_id and fallback_req_id != "-":
                req_id = fallback_req_id
        except Exception:
            pass

    return (req_id or "-", sess_id or "-", ana_id or "-")


class PrivacyAndContextLogFilter(logging.Filter):
    """
    Logging filter attached to root handlers that:
      1. Attaches `request_id`, `session_id`, and `analysis_id` to every LogRecord.
      2. Redacts emails, phone numbers, API keys, and resume text from log messages
         and format arguments.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        req_id, sess_id, ana_id = _resolve_active_ids()
        record.request_id = req_id
        record.session_id = sess_id
        record.analysis_id = ana_id

        # Redact both the message template and any interpolated arguments
        if isinstance(record.msg, str):
            record.msg = redact_sensitive_text(record.msg)
        else:
            record.msg = redact_sensitive_text(str(record.msg))

        if record.args:
            if isinstance(record.args, dict):
                record.args = {
                    k: (
                        "[REDACTED_RESUME_CONTENT]"
                        if "resume" in str(k).lower()
                        else redact_sensitive_text(v)
                    )
                    for k, v in record.args.items()
                }
            elif isinstance(record.args, tuple):
                record.args = tuple(
                    redact_sensitive_text(arg) if isinstance(arg, str) else arg
                    for arg in record.args
                )
            elif isinstance(record.args, str):
                record.args = redact_sensitive_text(record.args)

        return True


def resolve_log_level(raw_level: Optional[str] = None) -> int:
    level_name = (raw_level or os.getenv("LOG_LEVEL") or "INFO").strip().upper()
    numeric = getattr(logging, level_name, None)
    if isinstance(numeric, int):
        return numeric
    return logging.INFO


def configure_logging(app: Optional[Flask] = None, level: Optional[str] = None) -> logging.Logger:
    """
    Configures application-wide structured logging controlled by `LOG_LEVEL`,
    attaches PrivacyAndContextLogFilter, and binds Flask request/session IDs.
    """
    log_level = resolve_log_level(level)
    root_logger = logging.getLogger()
    root_logger.setLevel(log_level)

    formatter = logging.Formatter(
        fmt=(
            "%(asctime)s | %(levelname)-8s | req=%(request_id)s | sess=%(session_id)s | "
            "analysis=%(analysis_id)s | %(name)s | %(message)s"
        ),
        datefmt="%Y-%m-%dT%H:%M:%SZ",
    )

    context_filter = PrivacyAndContextLogFilter()

    # Replace existing handlers cleanly so repeated init calls do not duplicate lines
    for handler in list(root_logger.handlers):
        root_logger.removeHandler(handler)

    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setLevel(log_level)
    stream_handler.setFormatter(formatter)
    stream_handler.addFilter(context_filter)
    root_logger.addHandler(stream_handler)

    if app is not None:
        app.logger.handlers.clear()
        app.logger.propagate = True
        app.logger.setLevel(log_level)

        @app.before_request
        def _bind_request_logging_context() -> None:
            incoming_req = (request.headers.get("X-Request-ID") or "").strip()
            req_id = incoming_req[:64] if incoming_req else f"req-{uuid.uuid4().hex[:12]}"
            g.request_id = req_id

            if not session.get("user_id"):
                session["user_id"] = f"sess-{uuid.uuid4().hex[:12]}"
            sess_id = str(session["user_id"])

            bind_log_context(request_id=req_id, session_id=sess_id, analysis_id="-")

        @app.after_request
        def _attach_request_id_header(response):
            req_id = getattr(g, "request_id", None)
            if req_id:
                response.headers["X-Request-ID"] = req_id
            return response

        @app.teardown_request
        def _cleanup_logging_context(_exc) -> None:
            clear_log_context()

    return logging.getLogger("campus_agent")


def get_logger(name: str) -> logging.Logger:
    logger = logging.getLogger(name)
    if not any(isinstance(f, PrivacyAndContextLogFilter) for f in logger.filters):
        logger.addFilter(PrivacyAndContextLogFilter())
    return logger