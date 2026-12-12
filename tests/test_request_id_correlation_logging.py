import io
import json
import logging
import sys
import types
import unittest
from pathlib import Path


def _ensure_optional_stubs():
    if "dotenv" not in sys.modules:
        try:
            import dotenv  # noqa: F401
        except ImportError:
            mod = types.ModuleType("dotenv")
            mod.load_dotenv = lambda *args, **kwargs: False
            sys.modules["dotenv"] = mod

    if "flask" not in sys.modules:
        try:
            import flask  # noqa: F401
        except ImportError:
            flask_stub = types.ModuleType("flask")
            flask_stub.Flask = object
            flask_stub.g = types.SimpleNamespace()
            flask_stub.request = types.SimpleNamespace(headers={}, remote_addr="127.0.0.1", path="/")
            flask_stub.jsonify = lambda *a, **kw: (a, kw)
            flask_stub.flash = lambda *a, **kw: None
            flask_stub.redirect = lambda *a, **kw: None
            flask_stub.url_for = lambda endpoint, **kw: f"/{endpoint}"
            flask_stub.make_response = lambda *a, **kw: None
            flask_stub.render_template = lambda *a, **kw: ""
            flask_stub.session = {}
            flask_stub.current_app = types.SimpleNamespace(config={})
            flask_stub.Blueprint = lambda *a, **kw: object()
            flask_stub.has_request_context = lambda: False
            sys.modules["flask"] = flask_stub


try:
    import flask as _real_flask  # noqa: F401
    from app import app as flask_app

    _HAS_FLASK_APP = True
except (ImportError, SyntaxError):
    flask_app = None
    _HAS_FLASK_APP = False

_ensure_optional_stubs()

import config  # noqa: E402
from agents.resume_agent import ResumeAgent  # noqa: E402
from agents.skill_gap_agent import SkillGapAgent  # noqa: E402
from utils.logger import bind_log_context, clear_log_context  # noqa: E402
from utils.logger_config import (  # noqa: E402
    RequestIdFilter,
    SensitiveDataRedactionFilter,
    StandardTextFormatter,
    StructuredJsonFormatter,
    StructuredKeyValueFormatter,
    clear_sensitive_texts,
    configure_logging,
    get_current_request_id,
    redact_text,
    register_sensitive_text,
    set_current_request_id,
)


class TestRequestIdCorrelationAndLogFormat(unittest.TestCase):
    def setUp(self):
        self._stream = io.StringIO()
        configure_logging(log_level="INFO", log_format="key_value")
        root = logging.getLogger()
        for h in root.handlers:
            if isinstance(h, logging.StreamHandler):
                h.stream = self._stream
        set_current_request_id("-")
        clear_log_context()
        clear_sensitive_texts()

    def tearDown(self):
        set_current_request_id("-")
        clear_log_context()
        clear_sensitive_texts()

    def test_coordinator_and_subagent_logs_share_unique_request_id_and_structured_format(self):
        req_id = "req-1501-trace-xyz987"
        set_current_request_id(req_id)

        coord_logger = logging.getLogger("agents.coordinator")
        coord_logger.info("CoordinatorAgent: Starting analysis pipeline")

        ResumeAgent().process({"ats_score": 82, "summary": "Good", "strengths": ["Python"]})
        SkillGapAgent().process([{"skill": "Docker", "priority": "High"}])

        lines = [line for line in self._stream.getvalue().splitlines() if line.strip()]
        self.assertGreaterEqual(len(lines), 5)

        for line in lines:
            self.assertIn(f'request_id="{req_id}"', line)
            self.assertIn("level=INFO", line)
            self.assertRegex(line, r'^timestamp="\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z"')

        # Cross-bridge check: binding via utils.logger.bind_log_context also resolves via get_current_request_id()
        set_current_request_id("-")
        bind_log_context(request_id="req-bridge-456")
        self.assertEqual(get_current_request_id(), "req-bridge-456")

    def test_json_and_text_log_formatters_include_request_id(self):
        req_id = "req-format-check-999"
        set_current_request_id(req_id)

        for formatter, assertion in (
            (StructuredJsonFormatter(), lambda out: self.assertEqual(json.loads(out)["request_id"], req_id)),
            (StandardTextFormatter(), lambda out: self.assertIn(f"[req_id={req_id}]", out)),
        ):
            buf = io.StringIO()
            handler = logging.StreamHandler(buf)
            handler.setFormatter(formatter)
            handler.addFilter(RequestIdFilter())
            handler.addFilter(SensitiveDataRedactionFilter())

            test_logger = logging.getLogger("tests.formatter_check")
            test_logger.addHandler(handler)
            try:
                test_logger.info("Format verification entry")
            finally:
                test_logger.removeHandler(handler)

            assertion(buf.getvalue().strip())

    def test_resume_text_and_api_keys_are_never_logged(self):
        req_id = "req-redaction-1501"
        set_current_request_id(req_id)

        secret_resume = (
            "Aarav Sharma | aarav.sharma@example.edu | +91 9876543210\n"
            "EDUCATION\nB.Tech Computer Science GPA 9.1\n"
            "WORK EXPERIENCE\nBuilt distributed Python backend services and SQL pipelines."
        )
        google_key = "AIzaSySecretMockKey1234567890ABCDEFGHI"
        openai_key = "sk-proj-MockOpenAISecretKey9876543210"
        github_tok = "ghp_MockGitHubSecretToken1234567890"

        register_sensitive_text(secret_resume)

        # Configure temporary API keys on config to verify config-key scrubbing too
        orig_gemini = getattr(config, "GEMINI_API_KEY", "")
        orig_openai = getattr(config, "OPENAI_API_KEY", "")
        config.GEMINI_API_KEY = google_key
        config.OPENAI_API_KEY = openai_key
        try:
            test_logger = logging.getLogger("agents.coordinator")
            test_logger.info("Evaluating candidate: %s", secret_resume)
            test_logger.error("Auth failed with key=%s and %s and %s", google_key, openai_key, github_tok)
            test_logger.info("Candidate resume_text='%s'", secret_resume)
        finally:
            config.GEMINI_API_KEY = orig_gemini
            config.OPENAI_API_KEY = orig_openai

        output = self._stream.getvalue()
        self.assertIn(f'request_id="{req_id}"', output)
        self.assertNotIn("Aarav Sharma", output)
        self.assertNotIn("aarav.sharma@example.edu", output)
        self.assertNotIn("9876543210", output)
        self.assertNotIn(google_key, output)
        self.assertNotIn(openai_key, output)
        self.assertNotIn(github_tok, output)
        self.assertIn("[REDACTED_API_KEY]", output)

        # Direct redact_text helper checks
        redacted = redact_text(f"token={openai_key} google={google_key} email=foo@bar.com")
        self.assertNotIn(openai_key, redacted)
        self.assertNotIn(google_key, redacted)
        self.assertNotIn("foo@bar.com", redacted)

    @unittest.skipUnless(_HAS_FLASK_APP, "Flask dependencies not installed in local Python environment")
    def test_flask_requests_assign_unique_x_request_id_headers_and_correlate_logs(self):
        flask_app.config["TESTING"] = True
        with flask_app.test_client() as client:
            r1 = client.get("/")
            r2 = client.get("/")
            self.assertEqual(r1.status_code, 200)
            self.assertEqual(r2.status_code, 200)

            id1 = r1.headers.get("X-Request-ID")
            id2 = r2.headers.get("X-Request-ID")
            self.assertTrue(id1 and len(id1) >= 8)
            self.assertTrue(id2 and len(id2) >= 8)
            self.assertNotEqual(id1, id2)

            custom_id = "custom-req-1501-trace"
            r3 = client.get("/api/companies/General", headers={"X-Request-ID": custom_id})
            self.assertEqual(r3.headers.get("X-Request-ID"), custom_id)

            output = self._stream.getvalue()
            matching = [line for line in output.splitlines() if f'request_id="{custom_id}"' in line]
            self.assertGreaterEqual(len(matching), 1)


if __name__ == "__main__":
    unittest.main()
