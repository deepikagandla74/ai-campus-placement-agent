from pathlib import Path
import unittest

from utils.multi_jd_analyzer import (
    analyze_multiple_job_descriptions,
    extract_canonical_requirements,
)


REPO_ROOT = Path(__file__).resolve().parent.parent


class MultiJdAnalyzerTests(unittest.TestCase):
    def test_requires_two_to_ten_postings(self):
        too_few = analyze_multiple_job_descriptions([{"label": "Only One", "text": "Python and SQL developer role with Flask."}])
        self.assertFalse(too_few["success"])

        too_many = analyze_multiple_job_descriptions(["Python SQL Flask REST APIs developer role"] * 11)
        self.assertFalse(too_many["success"])

    def test_extraction_merges_aliases_and_computes_resume_coverage(self):
        extracted = extract_canonical_requirements("Looking for JS, K8s, and Postgres skills.")
        self.assertEqual(extracted, {"JavaScript", "Kubernetes", "PostgreSQL"})

        postings = [
            {"label": "Company A", "text": "We need Python, JS, Docker, and Postgres experience for backend services."},
            {"label": "Company B", "text": "Required skills: JavaScript, PostgreSQL, Docker, and Flask APIs."},
            {"label": "Company C", "text": "Hiring engineer proficient in JavaScript, Python, and Kubernetes."},
        ]
        resume = "Built full-stack web apps with JS, Python, and Flask."
        res = analyze_multiple_job_descriptions(postings, resume_text=resume)
        self.assertTrue(res["success"])

        by_skill = {item["skill"]: item for item in res["ranked_requirements"]}
        # JS and JavaScript merged across all 3 postings
        self.assertEqual(by_skill["JavaScript"]["mention_count"], 3)
        self.assertTrue(by_skill["JavaScript"]["covered_in_resume"])

        # PostgreSQL & Docker appear in 2/3 postings and are missing from resume -> frequent gaps
        self.assertEqual(by_skill["PostgreSQL"]["mention_count"], 2)
        self.assertFalse(by_skill["PostgreSQL"]["covered_in_resume"])
        self.assertTrue(by_skill["PostgreSQL"]["is_frequent_gap"])

        freq_skills = {item["skill"] for item in res["frequent_missing"]}
        self.assertTrue({"PostgreSQL", "Docker"}.issubset(freq_skills))

    def test_rankings_change_when_description_added_or_removed(self):
        base_postings = [
            {"label": "P1", "text": "Backend role requiring Python, SQL, and Docker experience."},
            {"label": "P2", "text": "Backend role requiring Python, React, and Docker experience."},
        ]
        res_two = analyze_multiple_job_descriptions(base_postings)
        top_two = {r["skill"]: r["mention_count"] for r in res_two["ranked_requirements"]}
        self.assertEqual(top_two["Python"], 2)
        self.assertEqual(top_two["React"], 1)

        # Add two more React-focused postings -> React overtakes Python
        expanded = base_postings + [
            {"label": "P3", "text": "Frontend role requiring React, TypeScript, and CSS."},
            {"label": "P4", "text": "UI role requiring React, TypeScript, and Next.js."},
        ]
        res_four = analyze_multiple_job_descriptions(expanded)
        self.assertEqual(res_four["ranked_requirements"][0]["skill"], "React")
        self.assertEqual(res_four["ranked_requirements"][0]["mention_count"], 3)

    def test_short_and_duplicate_descriptions_are_detected_and_reported(self):
        postings = [
            {"label": "A", "text": "Backend Engineer requiring Python, PostgreSQL, Docker, and REST APIs."},
            {"label": "B", "text": "Backend Engineer requiring Python, PostgreSQL, Docker, and REST APIs."},
            {"label": "C", "text": "Python dev"},
        ]
        res = analyze_multiple_job_descriptions(postings)
        self.assertTrue(res["success"])
        self.assertEqual(len(res["duplicate_postings"]), 1)
        self.assertEqual(res["duplicate_postings"][0]["label"], "B")
        self.assertEqual(res["duplicate_postings"][0]["duplicate_of"], "A")
        self.assertEqual(len(res["short_postings"]), 1)
        self.assertEqual(res["short_postings"][0]["label"], "C")
        self.assertGreaterEqual(len(res["warnings"]), 2)

    def test_ui_and_routes_exist(self):
        template = (REPO_ROOT / "templates" / "multi_jd_compare.html").read_text(encoding="utf-8")
        self.assertIn('id="jdEntriesContainer"', template)
        self.assertIn('id="btnRunMultiJd"', template)
        self.assertIn("/api/multi-jd/analyze", template)

        analysis_py = (REPO_ROOT / "routes" / "analysis.py").read_text(encoding="utf-8")
        self.assertIn("/multi-jd-analyzer", analysis_py)
        self.assertIn("/api/multi-jd/analyze", analysis_py)


if __name__ == "__main__":
    unittest.main()
