"""
Offline unit tests verifying bounded retries, strict retryable status filtering (429/500/503),
capped exponential backoff with jitter, and friendly error formatting in utils/gemini.py (#1499).
"""

import importlib.util
import os
import sys
import types
import unittest
from unittest.mock import patch

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

if importlib.util.find_spec("dotenv") is None and "dotenv" not in sys.modules:
    dotenv_stub = types.ModuleType("dotenv")
    dotenv_stub.load_dotenv = lambda *args, **kwargs: None
    sys.modules["dotenv"] = dotenv_stub

if importlib.util.find_spec("flask") is None and "flask" not in sys.modules:
    flask_stub = types.ModuleType("flask")
    flask_stub.has_request_context = lambda: False
    flask_stub.session = {}
    flask_stub.g = types.SimpleNamespace()
    flask_stub.request = types.SimpleNamespace(headers={}, args={}, path="/")
    sys.modules["flask"] = flask_stub

import config  # noqa: E402
from utils import gemini  # noqa: E402
from utils.llm.errors import (  # noqa: E402
    RETRYABLE_HTTP_STATUS_CODES,
    AIAnalysisError,
    format_ai_error_for_user,
)
from utils.llm.gemini_provider import GeminiProvider  # noqa: E402


class FakeHttpStatusError(Exception):
    """Lightweight offline error carrying an HTTP status code."""

    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code
        self.status_code = code


class FakeResponse:
    def __init__(self, text: str):
        self.text = text
        self.usage_metadata = types.SimpleNamespace(
            prompt_token_count=12,
            candidates_token_count=8,
            total_token_count=20,
        )


class MockModelsEndpoint:
    def __init__(self, outcomes):
        self._outcomes = list(outcomes)
        self.calls = 0

    def generate_content(self, *args, **kwargs):
        idx = self.calls
        self.calls += 1
        outcome = self._outcomes[idx] if idx < len(self._outcomes) else self._outcomes[-1]
        if isinstance(outcome, Exception):
            raise outcome
        return FakeResponse(outcome)


class MockGeminiClient:
    def __init__(self, outcomes):
        self.models = MockModelsEndpoint(outcomes)


class TestGeminiBoundedRetries(unittest.TestCase):
    def setUp(self):
        self.saved_key = getattr(config, "GEMINI_API_KEY", "")
        config.GEMINI_API_KEY = "AIzaSyTestFakeKeyValue1234567890ABCDEFG"

    def tearDown(self):
        config.GEMINI_API_KEY = self.saved_key

    def test_retryable_status_codes_exact_set_and_default_max_attempts(self):
        self.assertEqual(RETRYABLE_HTTP_STATUS_CODES, frozenset({429, 500, 503}))
        self.assertEqual(gemini.MAX_GEMINI_ATTEMPTS, 3)
        self.assertEqual(config.GEMINI_RETRY_ATTEMPTS, 2)
        self.assertEqual(config.GEMINI_MAX_ATTEMPTS, 3)

    def test_retries_up_to_3_attempts_on_429_500_503_and_exhausts_cleanly(self):
        for status_code in (429, 500, 503):
            with self.subTest(status_code=status_code):
                raw_exc = FakeHttpStatusError(
                    status_code,
                    f"HTTP {status_code} failure; key={config.GEMINI_API_KEY}; Traceback (most recent call last): stack...",
                )
                client = MockGeminiClient([raw_exc, raw_exc, raw_exc, '{"status": "should_not_reach"}'])
                delays = []

                with patch.object(gemini, "get_gemini_client", return_value=client), patch(
                    "utils.llm.service.get_provider", return_value=GeminiProvider()
                ):
                    with self.assertRaises(AIAnalysisError) as ctx:
                        gemini.generate_json_response(
                            system_instruction="Return JSON",
                            prompt="Test prompt",
                            initial_delay=0.5,
                            backoff_factor=2.0,
                            max_delay=5.0,
                            jitter=False,
                            _sleep_fn=delays.append,
                        )

                self.assertEqual(client.models.calls, 3)
                self.assertEqual(delays, [0.5, 1.0])

                friendly = format_ai_error_for_user(ctx.exception)
                self.assertNotIn("Traceback", friendly)
                self.assertNotIn("AIzaSy", friendly)
                self.assertNotIn("Traceback", ctx.exception.user_friendly_message)
                self.assertNotIn("AIzaSy", ctx.exception.user_friendly_message)
                self.assertTrue(len(friendly) > 10)

    def test_recovers_on_third_attempt_for_transient_errors(self):
        err_429 = FakeHttpStatusError(429, "429 Too Many Requests")
        err_503 = FakeHttpStatusError(503, "503 Service Unavailable")
        client = MockGeminiClient([err_429, err_503, '{"ok": true, "attempt": 3}'])
        delays = []

        with patch.object(gemini, "get_gemini_client", return_value=client), patch(
            "utils.llm.service.get_provider", return_value=GeminiProvider()
        ):
            result = gemini.generate_json_response(
                system_instruction="Return JSON",
                prompt="Test recovery",
                initial_delay=0.25,
                backoff_factor=2.0,
                max_delay=2.0,
                jitter=True,
                _sleep_fn=delays.append,
            )

        self.assertEqual(result, {"ok": True, "attempt": 3})
        self.assertEqual(client.models.calls, 3)
        self.assertEqual(len(delays), 2)
        self.assertGreaterEqual(delays[0], 0.25)
        self.assertLessEqual(delays[0], 2.0)
        self.assertGreaterEqual(delays[1], 0.5)
        self.assertLessEqual(delays[1], 2.0)

    def test_non_retryable_http_errors_fail_fast_in_single_attempt(self):
        for status_code in (400, 401, 403, 404, 408, 422, 502, 504):
            with self.subTest(status_code=status_code):
                client = MockGeminiClient(
                    [FakeHttpStatusError(status_code, f"HTTP {status_code} non-retryable error")]
                )
                delays = []

                with patch.object(gemini, "get_gemini_client", return_value=client), patch(
                    "utils.llm.service.get_provider", return_value=GeminiProvider()
                ):
                    with self.assertRaises(AIAnalysisError) as ctx:
                        gemini.generate_json_response(
                            system_instruction="Return JSON",
                            prompt="Test permanent error",
                            _sleep_fn=delays.append,
                        )

                self.assertEqual(client.models.calls, 1)
                self.assertEqual(delays, [])
                friendly = format_ai_error_for_user(ctx.exception)
                self.assertNotIn("Traceback", friendly)
                self.assertTrue(len(friendly) > 5)

    def test_max_attempts_argument_is_bounded_to_three(self):
        err_500 = FakeHttpStatusError(500, "500 Internal Server Error")
        client = MockGeminiClient([err_500] * 6)
        delays = []

        with patch.object(gemini, "get_gemini_client", return_value=client), patch(
            "utils.llm.service.get_provider", return_value=GeminiProvider()
        ):
            with self.assertRaises(AIAnalysisError):
                gemini.generate_text_response(
                    system_instruction="Plain text",
                    prompt="Test bounded max_attempts",
                    max_attempts=10,
                    initial_delay=0.5,
                    backoff_factor=2.0,
                    max_delay=1.5,
                    jitter=False,
                    _sleep_fn=delays.append,
                )

        self.assertEqual(client.models.calls, 3)
        self.assertEqual(delays, [0.5, 1.0])

    def test_exponential_backoff_with_jitter_is_strictly_capped(self):
        attempt_1_samples = [
            gemini.calculate_backoff_delay(
                attempt=1,
                initial_delay=1.0,
                backoff_factor=2.0,
                max_delay=3.0,
                use_jitter=True,
            )
            for _ in range(40)
        ]
        attempt_2_samples = [
            gemini.calculate_backoff_delay(
                attempt=2,
                initial_delay=1.0,
                backoff_factor=2.0,
                max_delay=3.0,
                use_jitter=True,
            )
            for _ in range(40)
        ]
        capped_samples = [
            gemini.calculate_backoff_delay(
                attempt=4,
                initial_delay=1.0,
                backoff_factor=2.0,
                max_delay=3.0,
                use_jitter=True,
            )
            for _ in range(40)
        ]

        self.assertGreater(len(set(attempt_1_samples)), 1)
        self.assertTrue(all(1.0 <= d <= 3.0 for d in attempt_1_samples))
        self.assertTrue(all(2.0 <= d <= 3.0 for d in attempt_2_samples))
        self.assertTrue(all(d == 3.0 for d in capped_samples))
        self.assertGreater(
            sum(attempt_2_samples) / len(attempt_2_samples),
            sum(attempt_1_samples) / len(attempt_1_samples),
        )


if __name__ == "__main__":
    unittest.main()
