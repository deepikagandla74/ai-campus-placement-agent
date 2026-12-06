"""
Unit tests for multi-category resume highlighting (skills, numbers, action verbs),
text preservation, HTML escaping, legend toggles, and scroll-to-match UI wiring.
"""

import html
import os
import re
import sys
import types
import unittest

if "dotenv" not in sys.modules:
    _dotenv_stub = types.ModuleType("dotenv")
    _dotenv_stub.load_dotenv = lambda *args, **kwargs: False
    sys.modules["dotenv"] = _dotenv_stub

from utils.resume_keyword_highlighter import (
    highlight_resume_annotated,
    highlight_resume_keywords,
    prepare_keyword_highlight_data,
)

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestResumeHighlightCategories(unittest.TestCase):
    def test_skills_numbers_and_verbs_highlighted_distinctly(self):
        text = "Engineered Python & FastAPI APIs, reducing latency by 45% for 10,000+ users."
        highlighted, counts = highlight_resume_annotated(
            text,
            matched_skills=["Python", "FastAPI"],
            action_verbs=["Engineered", "reducing"],
        )

        self.assertIn('<mark class="resume-keyword-matched">Python</mark>', highlighted)
        self.assertIn('<mark class="resume-keyword-matched">FastAPI</mark>', highlighted)
        self.assertIn(
            '<mark class="resume-highlight-number" data-highlight-type="number">45%</mark>',
            highlighted,
        )
        self.assertIn(
            '<mark class="resume-highlight-number" data-highlight-type="number">10,000+</mark>',
            highlighted,
        )
        self.assertIn(
            '<mark class="resume-highlight-verb" data-highlight-type="verb">Engineered</mark>',
            highlighted,
        )
        self.assertEqual(counts["skill"], 2)
        self.assertEqual(counts["number"], 2)
        self.assertGreaterEqual(counts["verb"], 1)

    def test_highlighting_never_changes_text_itself(self):
        samples = [
            "Built 3 microservices in Go & Docker; cut costs by $12k (30%).",
            "Developed C++ & Node.js tools in 2025.\nManaged 12 interns.",
            "Special chars: <tag> & \"quotes\" 'single' > < = 100%.",
        ]
        for raw in samples:
            highlighted, _ = highlight_resume_annotated(
                raw,
                matched_skills=["Go", "Docker", "C++", "Node.js"],
            )
            stripped = re.sub(r"</?mark\b[^>]*>", "", highlighted)
            self.assertEqual(html.unescape(stripped), raw)

    def test_all_special_characters_are_escaped(self):
        malicious = '<script>alert("xss")</script> Engineered Python & SQL by 50%.'
        highlighted, _ = highlight_resume_annotated(
            malicious,
            matched_skills=["Python", "SQL"],
        )
        self.assertNotIn("<script>", highlighted)
        self.assertNotIn("</script>", highlighted)
        self.assertIn("&lt;script&gt;alert(&quot;xss&quot;)&lt;/script&gt;", highlighted)
        self.assertIn('<mark class="resume-keyword-matched">Python</mark>', highlighted)

    def test_prepare_keyword_highlight_data_includes_counts_and_compat(self):
        record = {
            "id": "test-1",
            "company_name": "Acme",
            "resume_text": "Architected Python and FastAPI services improving throughput by 3x.",
            "results": {
                "job_match": {
                    "matched_skills": ["Python", "FastAPI"],
                    "missing_skills": ["Kubernetes"],
                }
            },
        }
        data = prepare_keyword_highlight_data(record)
        self.assertIn('<mark class="resume-keyword-matched">Python</mark>', data["highlighted_resume_html"])
        self.assertIn('<mark class="resume-keyword-matched">FastAPI</mark>', data["highlighted_resume_html"])
        self.assertIn("highlight_counts", data)
        self.assertGreaterEqual(data["highlight_counts"]["skill"], 2)
        self.assertGreaterEqual(data["highlight_counts"]["number"], 1)
        self.assertGreaterEqual(data["highlight_counts"]["verb"], 1)

        # Backwards-compatible helper still works
        legacy = highlight_resume_keywords("Python developer", ["Python"])
        self.assertEqual(legacy, '<mark class="resume-keyword-matched">Python</mark> developer')

    def test_dashboard_css_and_js_have_legend_keyboard_and_scroll_controls(self):
        with open(os.path.join(REPO_ROOT, "templates", "dashboard.html"), "r", encoding="utf-8") as f:
            dash_html = f.read()
        with open(os.path.join(REPO_ROOT, "static", "css", "style.css"), "r", encoding="utf-8") as f:
            css = f.read()
        with open(os.path.join(REPO_ROOT, "static", "js", "script.js"), "r", encoding="utf-8") as f:
            js = f.read()

        for id_attr in ("resumeHighlightLegend", "toggleHighlightSkill", "toggleHighlightNumber", "toggleHighlightVerb"):
            self.assertIn(id_attr, dash_html)
        self.assertIn("btn-find-in-resume", dash_html)

        self.assertIn(".resume-highlight-number", css)
        self.assertIn(".resume-highlight-verb", css)
        self.assertIn(".hide-number-highlights", css)
        self.assertIn(".hide-verb-highlights", css)
        self.assertIn("dashed", css)
        self.assertIn("dotted", css)

        self.assertIn("resume-category-toggle", js)
        self.assertIn("btn-find-in-resume", js)
        self.assertIn("scrollIntoView", js)
        self.assertIn("tabindex", js)


if __name__ == "__main__":
    unittest.main()
