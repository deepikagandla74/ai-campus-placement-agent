"""
Tests for browser-only interview question speech synthesis controls:
- No audio data sent to any server (no fetch/XHR in question_speech.js)
- Unsupported browsers hide Listen buttons and show the note
- Speed setting remembered in sessionStorage
- Speed, voice, stop controls and Listen buttons present across question views
"""

import os
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestQuestionSpeechSynthesis(unittest.TestCase):
    def test_js_uses_browser_speech_only_and_remembers_session_speed(self):
        js_path = os.path.join(REPO_ROOT, "static", "js", "question_speech.js")
        self.assertTrue(os.path.exists(js_path))
        with open(js_path, "r", encoding="utf-8") as f:
            js = f.read()

        # Browser-only speech synthesis, zero server audio requests
        self.assertIn("speechSynthesis", js)
        self.assertIn("SpeechSynthesisUtterance", js)
        self.assertIn("getVoices", js)
        self.assertIn("synth.cancel()", js)
        self.assertNotIn("fetch(", js)
        self.assertNotIn("XMLHttpRequest", js)

        # Speed persisted for session
        self.assertIn("sessionStorage", js)
        self.assertIn("interviewSpeechRate", js)

        # Unsupported browser handling: hides buttons/bars, shows note
        self.assertIn("speech-unavailable-note", js)
        self.assertIn('btn.classList.add("d-none")', js)
        self.assertIn('note.classList.remove("d-none")', js)

    def test_controls_bar_has_speed_voice_stop_and_unsupported_note(self):
        bar_path = os.path.join(REPO_ROOT, "templates", "_speech_controls_bar.html")
        self.assertTrue(os.path.exists(bar_path))
        with open(bar_path, "r", encoding="utf-8") as f:
            bar_html = f.read()

        for token in (
            "speech-rate-select",
            "speech-voice-select",
            "btn-stop-question-speech",
            "speech-unavailable-note",
        ):
            self.assertIn(token, bar_html)

    def test_interview_question_templates_include_listen_button_and_controls(self):
        templates = (
            "dashboard.html",
            "interview_bookmarks.html",
            "hr_answer_bank.html",
            "interview_flashcards.html",
        )
        for name in templates:
            path = os.path.join(REPO_ROOT, "templates", name)
            with open(path, "r", encoding="utf-8") as f:
                content = f.read()
            self.assertIn("btn-listen-question", content, f"{name} missing Listen button")
            self.assertIn("_speech_controls_bar.html", content, f"{name} missing controls bar")
            self.assertIn("question_speech.js", content, f"{name} missing question_speech.js")


if __name__ == "__main__":
    unittest.main()
