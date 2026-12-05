import ast
import os
import sys
import time
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

try:
    import config  # noqa: E402
except ImportError:
    config = None
from utils.session_timeout_service import (  # noqa: E402
    compute_session_countdown,
    format_countdown_mm_ss,
    get_session_timing_config,
    is_sensitive_field_metadata,
)

try:
    from routes import create_app  # noqa: E402

    HAS_FLASK = True
except ImportError:
    create_app = None
    HAS_FLASK = False


class TestSessionTimingConfigAndCountdown(unittest.TestCase):
    def test_timing_settings_are_configurable_in_config(self):
        if config is not None:
            self.assertTrue(hasattr(config, "SESSION_TIMEOUT_MINUTES"))
            self.assertTrue(hasattr(config, "SESSION_TIMEOUT_SECONDS"))
            self.assertTrue(hasattr(config, "SESSION_WARNING_SECONDS"))
            self.assertTrue(hasattr(config, "SESSION_KEEPALIVE_INTERVAL_SECONDS"))
            self.assertTrue(hasattr(config, "SESSION_DRAFT_AUTOSAVE_MS"))
            self.assertGreater(config.SESSION_TIMEOUT_SECONDS, 0)
            self.assertGreater(config.SESSION_WARNING_SECONDS, 0)
            self.assertGreaterEqual(config.SESSION_KEEPALIVE_INTERVAL_SECONDS, 5)
            self.assertGreaterEqual(config.SESSION_DRAFT_AUTOSAVE_MS, 50)
        else:
            tree = ast.parse((REPO_ROOT / "config.py").read_text(encoding="utf-8"))
            assigned = {
                target.id
                for node in tree.body
                if isinstance(node, ast.Assign)
                for target in node.targets
                if isinstance(target, ast.Name)
            }
            for expected_name in (
                "SESSION_TIMEOUT_MINUTES",
                "SESSION_TIMEOUT_SECONDS",
                "SESSION_WARNING_SECONDS",
                "SESSION_KEEPALIVE_INTERVAL_SECONDS",
                "SESSION_DRAFT_AUTOSAVE_MS",
            ):
                self.assertIn(expected_name, assigned)

    def test_app_config_overrides_timing_and_clamps_warning(self):
        cfg = get_session_timing_config(
            {
                "SESSION_TIMEOUT_SECONDS": 600,
                "SESSION_WARNING_SECONDS": 180,
                "SESSION_KEEPALIVE_INTERVAL_SECONDS": 30,
                "SESSION_DRAFT_AUTOSAVE_MS": 250,
            }
        )
        self.assertEqual(cfg["timeout_seconds"], 600)
        self.assertEqual(cfg["warning_seconds"], 180)
        self.assertEqual(cfg["keepalive_interval_seconds"], 30)
        self.assertEqual(cfg["draft_autosave_ms"], 250)

        clamped = get_session_timing_config(
            {
                "SESSION_TIMEOUT_SECONDS": 60,
                "SESSION_WARNING_SECONDS": 120,
            }
        )
        self.assertEqual(clamped["warning_seconds"], 59)

    def test_countdown_warning_threshold_and_session_extension(self):
        base_now = 1_700_000_000.0
        # 100s idle out of 600s -> 500s left, outside 180s warning threshold
        before_warn = compute_session_countdown(
            base_now - 100,
            now=base_now,
            timeout_seconds=600,
            warning_seconds=180,
        )
        self.assertFalse(before_warn["warning"])
        self.assertFalse(before_warn["expired"])
        self.assertEqual(before_warn["remaining_seconds"], 500)
        self.assertEqual(before_warn["formatted_remaining"], "08:20")

        # 420s idle out of 600s -> 180s left, triggers warning
        at_warn = compute_session_countdown(
            base_now - 420,
            now=base_now,
            timeout_seconds=600,
            warning_seconds=180,
        )
        self.assertTrue(at_warn["warning"])
        self.assertFalse(at_warn["expired"])
        self.assertEqual(at_warn["remaining_seconds"], 180)
        self.assertEqual(at_warn["formatted_remaining"], "03:00")

        # User clicks "Stay signed in" -> last_activity reset to now
        after_extend = compute_session_countdown(
            base_now,
            now=base_now + 1,
            timeout_seconds=600,
            warning_seconds=180,
        )
        self.assertFalse(after_extend["warning"])
        self.assertFalse(after_extend["expired"])
        self.assertGreaterEqual(after_extend["remaining_seconds"], 599)

        # Past timeout -> expired
        expired = compute_session_countdown(
            base_now - 605,
            now=base_now,
            timeout_seconds=600,
            warning_seconds=180,
        )
        self.assertTrue(expired["expired"])
        self.assertFalse(expired["warning"])
        self.assertEqual(expired["remaining_seconds"], 0)
        self.assertEqual(format_countdown_mm_ss(0), "00:00")


class TestSensitiveFieldExclusion(unittest.TestCase):
    def test_passwords_and_tokens_are_never_eligible_for_storage(self):
        for kwargs in (
            {"field_type": "password", "field_name": "password"},
            {"field_type": "hidden", "field_name": "csrf_token"},
            {"field_name": "access_token"},
            {"field_id": "resetTokenInput"},
            {"field_name": "api_key"},
            {"field_name": "otp_code"},
            {"autocomplete": "current-password", "field_name": "secret"},
            {"data_sensitive": "true", "field_name": "notes"},
            {"field_type": "file", "field_name": "resume"},
        ):
            with self.subTest(kwargs=kwargs):
                self.assertTrue(is_sensitive_field_metadata(**kwargs))

    def test_long_text_draft_fields_are_allowed(self):
        for kwargs in (
            {"field_id": "jdInput", "field_name": "job_description"},
            {"field_id": "answerInput", "field_name": ""},
            {"field_id": "resumeTextInput", "field_name": "resume_text"},
            {"field_id": "noteContent", "field_name": "content"},
        ):
            with self.subTest(kwargs=kwargs):
                self.assertFalse(is_sensitive_field_metadata(**kwargs))


class TestClientModulesContract(unittest.TestCase):
    def test_non_blocking_warning_and_stay_signed_in_button(self):
        common_js = (REPO_ROOT / "static/js/modules/common.js").read_text(encoding="utf-8")
        script_js = (REPO_ROOT / "static/js/script.js").read_text(encoding="utf-8")

        for js_src in (common_js, script_js):
            self.assertIn("sessionExpiryBanner", js_src)
            self.assertIn("session-warning-toast", js_src)
            self.assertIn('role", "status"', js_src)
            self.assertIn("Stay signed in", js_src)
            self.assertIn("btnExtendSession", js_src)
            self.assertIn("/api/session/keep-alive", js_src)
            self.assertIn("keepAliveIntervalMs", js_src)
            # Non-blocking banner must not use static modal backdrop lock
            self.assertNotIn('data-bs-backdrop", "static"', js_src)
            self.assertIn("/logout?expired=1", js_src)

    def test_session_draft_module_uses_session_storage_and_protects_credentials(self):
        drafts_js = (REPO_ROOT / "static/js/modules/session_drafts.js").read_text(encoding="utf-8")
        self.assertIn("sessionStorage", drafts_js)
        self.assertNotIn("localStorage", drafts_js)
        self.assertIn("password", drafts_js)
        self.assertIn("csrf", drafts_js)
        self.assertIn("token", drafts_js)
        self.assertIn("btn-restore-session-draft", drafts_js)
        self.assertIn("Restore text", drafts_js)
        self.assertIn("clearFormDrafts", drafts_js)
        self.assertIn("clearFieldDraft", drafts_js)
        self.assertIn("markFormPendingSubmit", drafts_js)
        self.assertIn("loginPreservedDraftNotice", drafts_js)

    def test_analysis_and_interview_modules_handle_401_and_clear_on_submit(self):
        analysis_js = (REPO_ROOT / "static/js/modules/analysis.js").read_text(encoding="utf-8")
        interview_js = (REPO_ROOT / "static/js/modules/interview.js").read_text(encoding="utf-8")

        self.assertIn("SessionDraftManager.clearFormDrafts", analysis_js)
        self.assertIn("SessionDraftManager.markFormPendingSubmit", analysis_js)
        self.assertIn("response.status === 401", analysis_js)

        self.assertIn("SessionDraftManager.saveFieldDraft", interview_js)
        self.assertIn("SessionDraftManager.clearFieldDraft", interview_js)
        self.assertIn("response.status === 401", interview_js)

    def test_base_template_loads_common_session_module(self):
        base_html = (REPO_ROOT / "templates/base.html").read_text(encoding="utf-8")
        self.assertIn("js/modules/common.js", base_html)


@unittest.skipUnless(HAS_FLASK, "Flask application dependencies not installed")
class TestSessionWarningAndLogoutRoutes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app(
            {
                "TESTING": True,
                "WTF_CSRF_ENABLED": False,
                "SESSION_TIMEOUT_SECONDS": 600,
                "SESSION_WARNING_SECONDS": 180,
                "SESSION_KEEPALIVE_INTERVAL_SECONDS": 30,
                "SESSION_DRAFT_AUTOSAVE_MS": 250,
            }
        )
        cls.client = cls.app.test_client()

    def test_session_status_and_keepalive_respect_configured_timing(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = "student_123"
            sess["user_name"] = "Student"
            sess["last_activity"] = time.time() - 450  # 150s remaining <= 180s warning

        status_resp = self.client.get("/api/session/status")
        self.assertEqual(status_resp.status_code, 200)
        data = status_resp.get_json()
        self.assertTrue(data["authenticated"])
        self.assertTrue(data["warning"])
        self.assertFalse(data["expired"])
        self.assertEqual(data["timeout_seconds"], 600)
        self.assertEqual(data["warning_seconds"], 180)
        self.assertEqual(data["keepalive_interval_seconds"], 30)
        self.assertEqual(data["draft_autosave_ms"], 250)

        keep_resp = self.client.post("/api/session/keep-alive")
        self.assertEqual(keep_resp.status_code, 200)
        keep_data = keep_resp.get_json()
        self.assertEqual(keep_data["status"], "ok")
        self.assertEqual(keep_data["remaining_seconds"], 600)

        after_resp = self.client.get("/api/session/status")
        self.assertFalse(after_resp.get_json()["warning"])

    def test_expired_logout_preserves_session_drafts_while_manual_logout_clears(self):
        expired_resp = self.client.get("/logout?expired=1&next=/", follow_redirects=False)
        self.assertEqual(expired_resp.status_code, 302)
        self.assertIn("expired=1", expired_resp.headers.get("Location", ""))
        expired_cookies = expired_resp.headers.getlist("Set-Cookie")
        self.assertTrue(any("session_expired_preserve_drafts=1" in c for c in expired_cookies))
        self.assertFalse(any("session_drafts_cleared=1" in c for c in expired_cookies))

        manual_resp = self.client.get("/logout?expired=0", follow_redirects=False)
        self.assertEqual(manual_resp.status_code, 302)
        manual_cookies = manual_resp.headers.getlist("Set-Cookie")
        self.assertTrue(any("session_drafts_cleared=1" in c for c in manual_cookies))


if __name__ == "__main__":
    unittest.main()
