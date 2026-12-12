import json
import os
import sqlite3
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import jinja2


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
from db.migrations import run_migrations  # noqa: E402
from utils.database import (  # noqa: E402
    create_interview_session,
    get_db_connection,
    get_interview_answers,
    get_interview_session,
    init_db,
    save_analysis,
    update_interview_session,
)
from utils.interview_session_service import (  # noqa: E402
    STATUS_IN_PROGRESS,
    STATUS_PAUSED,
    SessionCompletedError,
    ensure_interview_session_pause_table,
    pause_interview_session,
    resume_interview_session,
)


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _sample_questions():
    return [
        {"index": 0, "type": "HR", "question": "Tell me about yourself.", "is_behavioral": False},
        {"index": 1, "type": "Technical", "question": "Explain database indexing.", "is_behavioral": False},
        {"index": 2, "type": "Behavioral", "question": "Describe a production outage you resolved.", "is_behavioral": True},
        {"index": 3, "type": "Technical", "question": "How does HTTP caching work?", "is_behavioral": False},
    ]


def _render_interview_template(interview_session, analysis_id="aid-1504", session_id="aid-1504"):
    loader = jinja2.FileSystemLoader(str(PROJECT_ROOT / "templates"))
    env = jinja2.Environment(loader=loader, autoescape=True, undefined=jinja2.ChainableUndefined)
    env.globals["url_for"] = lambda endpoint, **kwargs: f"/{endpoint}"
    env.globals["csrf_token"] = lambda: "test-csrf"
    env.globals["rate_limit_status"] = lambda scope: {
        "limit": 30,
        "remaining": 29,
        "reset_seconds": 3600,
        "daily_limit": 50,
        "daily_remaining": 49,
        "daily_used": 1,
        "daily_reset_seconds": 3600,
    }
    env.globals["_t"] = lambda key, default="": default
    env.globals["branding"] = {
        "primary_color": "#1a73e8",
        "short_name": "AI Campus",
        "product_name": "AI Campus Placement Agent",
    }
    tmpl = env.get_template("interview.html")
    return tmpl.render(
        interview=interview_session,
        session_summary=None,
        analysis_id=analysis_id,
        session_id=session_id,
        active_round="All",
        selected_difficulty="Intermediate",
        difficulty_meta={"label": "Intermediate"},
        available_styles=[],
        current_style="friendly",
        style_meta={"name": "Friendly", "badge_class": "bg-primary", "icon": "fa-smile"},
        company_name="ExampleCorp",
    )


class TestSQLiteInterviewPersistenceAndResume(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "test_interview_persistence.db"
        self._orig_db_path = config.DATABASE_PATH
        self._orig_cfg_db_path = getattr(config.Config, "DATABASE_PATH", self._orig_db_path)
        config.DATABASE_PATH = str(self.db_path)
        config.Config.DATABASE_PATH = str(self.db_path)

        init_db()
        run_migrations(str(self.db_path))
        conn = get_db_connection()
        ensure_interview_session_pause_table(conn)
        conn.close()

        self.analysis_id = "analysis-persist-1504"
        self.session_id = "analysis-persist-1504"
        save_analysis(
            analysis_id=self.analysis_id,
            resume_filename="resume.pdf",
            company_name="ExampleCorp",
            job_description="Backend Intern",
            results_dict={
                "resume_analysis": {"ats_score": 82},
                "interview_questions": {
                    "hr": ["Tell me about yourself."],
                    "technical": ["Explain database indexing.", "How does HTTP caching work?"],
                    "behavioral": ["Describe a production outage you resolved."],
                },
            },
            student_id="student-1",
        )
        create_interview_session(self.session_id, self.analysis_id, _sample_questions())

    def tearDown(self):
        config.DATABASE_PATH = self._orig_db_path
        config.Config.DATABASE_PATH = self._orig_cfg_db_path
        self._tmpdir.cleanup()

    def test_every_answer_and_score_is_saved_to_sqlite_as_submitted(self):
        ans_0 = {
            "question_index": 0,
            "type": "HR",
            "question": "Tell me about yourself.",
            "answer": "Final-year CS student specializing in Python backend systems.",
            "evaluation": {
                "technical_accuracy": 80,
                "communication_score": 86,
                "confidence_score": 82,
                "verbal_clarity_score": 84,
                "feedback": "Clear introduction.",
                "suggestions": ["Highlight one flagship project."],
            },
            "attempt_number": 1,
        }
        update_interview_session(self.session_id, current_question_index=1, answers_list=[ans_0], completed=False)

        # Verify immediately in raw SQLite table `interview_answers` and `interviews`
        raw_conn = sqlite3.connect(str(self.db_path))
        raw_conn.row_factory = sqlite3.Row
        rows = raw_conn.execute(
            "SELECT * FROM interview_answers WHERE session_id = ? ORDER BY question_index ASC",
            (self.session_id,),
        ).fetchall()
        raw_conn.close()

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["question_index"], 0)
        self.assertEqual(rows[0]["answer_text"], ans_0["answer"])
        self.assertAlmostEqual(rows[0]["score"], 83.0)

        # Submit second answer and verify incremental SQLite save
        ans_1 = {
            "question_index": 1,
            "type": "Technical",
            "question": "Explain database indexing.",
            "answer": "B-tree indexes avoid full table scans at the cost of write overhead.",
            "evaluation": {
                "technical_accuracy": 90,
                "communication_score": 88,
                "confidence_score": 86,
                "verbal_clarity_score": 88,
                "score": 89,
                "feedback": "Accurate explanation.",
                "suggestions": [],
            },
            "attempt_number": 1,
        }
        update_interview_session(
            self.session_id,
            current_question_index=2,
            answers_list=[ans_0, ans_1],
            completed=False,
        )

        persisted = get_interview_answers(self.session_id)
        self.assertEqual(len(persisted), 2)
        self.assertEqual(persisted[0]["answer_text"], ans_0["answer"])
        self.assertEqual(persisted[1]["answer_text"], ans_1["answer"])
        self.assertAlmostEqual(persisted[1]["score"], 89.0)

        # Resetting session clears both answers_json and interview_answers rows
        update_interview_session(self.session_id, current_question_index=0, answers_list=[], completed=False)
        self.assertEqual(get_interview_answers(self.session_id), [])
        self.assertEqual(get_interview_session(self.session_id)["answers"], [])

    def test_resuming_session_continues_at_next_unanswered_question(self):
        # Pause while still at question 0, then simulate two answers submitted afterward
        pause_interview_session(
            session_id=self.session_id,
            student_id="student-1",
            draft_answer="Initial notes",
            question_index=0,
        )
        answers = [
            {
                "question_index": 0,
                "type": "HR",
                "question": "Tell me about yourself.",
                "answer": "CS senior building APIs.",
                "evaluation": {"technical_accuracy": 75, "communication_score": 80, "confidence_score": 78, "feedback": "Good", "suggestions": []},
            },
            {
                "question_index": 1,
                "type": "Technical",
                "question": "Explain database indexing.",
                "answer": "Indexes speed up WHERE and JOIN lookups.",
                "evaluation": {"technical_accuracy": 85, "communication_score": 82, "confidence_score": 84, "feedback": "Solid", "suggestions": []},
            },
        ]
        update_interview_session(self.session_id, current_question_index=2, answers_list=answers, completed=False)

        # Resume must advance to next unanswered question (index 2), NOT regress to paused index 0
        resumed = resume_interview_session(session_id=self.session_id, student_id="student-1")
        self.assertEqual(resumed["status"], STATUS_IN_PROGRESS)
        self.assertEqual(resumed["current_question_index"], 2)
        self.assertEqual(resumed["answered_count"], 2)
        self.assertEqual(resumed["current_question"]["question"], "Describe a production outage you resolved.")

        # Rendering interview.html resumes at Question 3 (index 2) and preserves prior bubbles + scores
        session_record = get_interview_session(self.session_id)
        html = _render_interview_template(session_record, self.analysis_id, self.session_id)
        self.assertIn("CS senior building APIs.", html)
        self.assertIn("Indexes speed up WHERE and JOIN lookups.", html)
        self.assertIn("Active Question 3", html)
        self.assertIn("Describe a production outage you resolved.", html)
        self.assertIn('data-question-index="2"', html)
        self.assertNotIn("completedSessionBanner", html)

    def test_completed_session_cannot_be_resumed_or_paused(self):
        all_answers = [
            {
                "question_index": idx,
                "type": q["type"],
                "question": q["question"],
                "answer": f"Completed answer {idx}",
                "evaluation": {"technical_accuracy": 85, "communication_score": 85, "confidence_score": 85, "feedback": "Good", "suggestions": []},
            }
            for idx, q in enumerate(_sample_questions())
        ]
        update_interview_session(self.session_id, current_question_index=3, answers_list=all_answers, completed=True)

        with self.assertRaises(SessionCompletedError):
            resume_interview_session(session_id=self.session_id, student_id="student-1")

        with self.assertRaises(SessionCompletedError):
            pause_interview_session(session_id=self.session_id, student_id="student-1", draft_answer="hack")

        # Returned interview page shows read-only completion state and hides active question/form
        session_record = get_interview_session(self.session_id)
        html = _render_interview_template(session_record, self.analysis_id, self.session_id)
        self.assertIn("completedSessionBanner", html)
        self.assertIn("Completed sessions cannot be resumed.", html)
        self.assertNotIn("currentQuestionBubble", html)
        self.assertNotIn('id="chatForm"', html)

    @unittest.skipUnless(_HAS_FLASK_APP, "Flask app dependencies not installed in local Python environment")
    def test_flask_endpoints_resume_next_question_and_block_completed_sessions(self):
        flask_app.config["TESTING"] = True
        flask_app.config["WTF_CSRF_ENABLED"] = False

        mock_eval = {
            "confidence_score": 84,
            "communication_score": 86,
            "technical_accuracy": 88,
            "verbal_clarity_score": 85,
            "feedback": "Strong structured explanation.",
            "suggestions": ["Include metrics."],
        }

        with flask_app.test_client() as client:
            with client.session_transaction() as sess:
                sess["user_id"] = "student-1"

            # Submit Q0 & Q1
            with patch("routes.interview.live_interview_agent.evaluate_answer", return_value=dict(mock_eval)):
                r0 = client.post(f"/interview/{self.analysis_id}/submit", json={"session_id": self.session_id, "answer": "Answer 0", "question_index": 0})
                self.assertEqual(r0.status_code, 200)
                r1 = client.post(f"/interview/{self.analysis_id}/submit", json={"session_id": self.session_id, "answer": "Answer 1", "question_index": 1})
                self.assertEqual(r1.status_code, 200)

            # Returning to interview URL resumes at next question (Question 3 / index 2)
            page_mid = client.get(f"/interview/{self.analysis_id}")
            self.assertEqual(page_mid.status_code, 200)
            html_mid = page_mid.get_data(as_text=True)
            self.assertIn("Answer 0", html_mid)
            self.assertIn("Answer 1", html_mid)
            self.assertIn("Active Question 3", html_mid)
            self.assertIn('data-question-index="2"', html_mid)

            # Finish remaining questions
            with patch("routes.interview.live_interview_agent.evaluate_answer", return_value=dict(mock_eval)):
                r2 = client.post(f"/interview/{self.analysis_id}/submit", json={"session_id": self.session_id, "answer": "Answer 2", "question_index": 2})
                self.assertEqual(r2.status_code, 200)
                r3 = client.post(f"/interview/{self.analysis_id}/submit", json={"session_id": self.session_id, "answer": "Answer 3", "question_index": 3})
                self.assertEqual(r3.status_code, 200)
                self.assertTrue(r3.get_json()["completed"])

            # Completed session cannot be resumed via API or re-submitted
            res_resume = client.post(f"/api/interview/{self.session_id}/resume")
            self.assertEqual(res_resume.status_code, 409)
            self.assertTrue(res_resume.get_json()["completed"])

            res_submit_after = client.post(f"/interview/{self.analysis_id}/submit", json={"session_id": self.session_id, "answer": "Late answer", "question_index": 0})
            self.assertEqual(res_submit_after.status_code, 409)
            self.assertTrue(res_submit_after.get_json()["completed"])

            # Returning to URL shows completed lock banner and cannot resume
            page_done = client.get(f"/interview/{self.analysis_id}")
            self.assertEqual(page_done.status_code, 200)
            html_done = page_done.get_data(as_text=True)
            self.assertIn("completedSessionBanner", html_done)
            self.assertNotIn('id="chatForm"', html_done)


if __name__ == "__main__":
    unittest.main()
