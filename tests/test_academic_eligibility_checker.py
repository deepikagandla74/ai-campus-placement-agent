"""
Unit tests for the Academic Eligibility Checker:
- Data file schema & valid last_updated date on every entry
- Rejecting entries without a last_updated date
- Accurate eligible / not_eligible evaluation against entered values
- Missing data returning 'unknown' instead of 'eligible'
- Route & template official policy notice + last-updated display
"""

import os
import unittest

from utils.academic_eligibility_checker import (
    DEFAULT_CRITERIA_PATH,
    evaluate_student_eligibility,
    load_eligibility_criteria,
    validate_company_entries,
)

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestAcademicEligibilityChecker(unittest.TestCase):
    def test_data_file_loads_and_all_entries_have_last_updated(self):
        self.assertTrue(os.path.exists(DEFAULT_CRITERIA_PATH))
        data = load_eligibility_criteria()
        self.assertGreaterEqual(len(data["companies"]), 5)
        self.assertIn("placement cell", data["official_notice"].lower())
        for comp in data["companies"]:
            self.assertIn("min_tenth_pct", comp)
            self.assertIn("min_twelfth_pct", comp)
            self.assertIn("min_degree_pct", comp)
            self.assertIn("max_active_backlogs", comp)
            self.assertIn("allowed_branches", comp)
            self.assertTrue(comp.get("last_updated"))

    def test_rejects_entries_without_last_updated_date(self):
        with self.assertRaises(ValueError):
            validate_company_entries([
                {
                    "name": "NoDate Corp",
                    "min_tenth_pct": 60,
                    "min_twelfth_pct": 60,
                    "min_degree_pct": 60,
                    "max_active_backlogs": 0,
                    "allowed_branches": ["CSE"],
                }
            ])

        with self.assertRaises(ValueError):
            validate_company_entries([
                {
                    "name": "BadDate Corp",
                    "last_updated": "not-a-date",
                }
            ])

    def test_results_match_entered_values_and_data_file(self):
        student = {
            "tenth_pct": 68.0,
            "twelfth_pct": 68.0,
            "degree_pct": 72.0,
            "active_backlogs": 0,
            "branch": "CSE",
        }
        eval_res = evaluate_student_eligibility(student)
        by_name = {r["name"]: r for r in eval_res["results"]}

        # Amazon requires 65/65/70, 0 backlogs, CSE -> eligible
        self.assertEqual(by_name["Amazon"]["status"], "eligible")
        self.assertTrue(by_name["Amazon"]["eligible"])

        # Google requires 75/75/80 -> not_eligible with reasons
        self.assertEqual(by_name["Google"]["status"], "not_eligible")
        self.assertFalse(by_name["Google"]["eligible"])
        self.assertIn("10th percentage", by_name["Google"]["reason"])
        self.assertIn("Degree percentage", by_name["Google"]["reason"])

        # Student with 1 backlog -> Wipro (max 1) eligible, Infosys (max 0) not_eligible
        backlog_student = {
            "tenth_pct": 70.0,
            "twelfth_pct": 70.0,
            "degree_pct": 70.0,
            "active_backlogs": 1,
            "branch": "IT",
        }
        backlog_res = {r["name"]: r for r in evaluate_student_eligibility(backlog_student)["results"]}
        self.assertEqual(backlog_res["Wipro"]["status"], "eligible")
        self.assertEqual(backlog_res["Infosys"]["status"], "not_eligible")
        self.assertIn("backlog", backlog_res["Infosys"]["reason"].lower())

        # Disallowed branch -> Google not_eligible for MECH
        mech_student = {
            "tenth_pct": 85.0,
            "twelfth_pct": 85.0,
            "degree_pct": 85.0,
            "active_backlogs": 0,
            "branch": "MECH",
        }
        mech_res = {r["name"]: r for r in evaluate_student_eligibility(mech_student)["results"]}
        self.assertEqual(mech_res["Google"]["status"], "not_eligible")
        self.assertIn("Branch", mech_res["Google"]["reason"])

    def test_missing_data_shows_unknown_instead_of_eligible(self):
        # Missing degree_pct and branch -> must never be 'eligible'
        partial_student = {
            "tenth_pct": 90.0,
            "twelfth_pct": 90.0,
            "degree_pct": "",
            "active_backlogs": 0,
            "branch": "",
        }
        eval_res = evaluate_student_eligibility(partial_student)
        self.assertEqual(eval_res["counts"]["eligible"], 0)
        self.assertEqual(eval_res["counts"]["unknown"], eval_res["counts"]["total"])
        for r in eval_res["results"]:
            self.assertEqual(r["status"], "unknown")
            self.assertFalse(r["eligible"])
            self.assertIn("Missing data", r["reason"])

        # Missing company threshold -> unknown
        custom_companies = [
            {
                "name": "Partial Co",
                "min_tenth_pct": 60.0,
                "min_twelfth_pct": None,
                "min_degree_pct": 60.0,
                "max_active_backlogs": 0,
                "allowed_branches": ["CSE"],
                "last_updated": "2026-09-01",
            }
        ]
        full_student = {
            "tenth_pct": 80.0,
            "twelfth_pct": 80.0,
            "degree_pct": 80.0,
            "active_backlogs": 0,
            "branch": "CSE",
        }
        comp_res = evaluate_student_eligibility(full_student, companies=custom_companies)
        self.assertEqual(comp_res["results"][0]["status"], "unknown")
        self.assertFalse(comp_res["results"][0]["eligible"])

    def test_template_and_routes_exist(self):
        with open(os.path.join(REPO_ROOT, "templates", "eligibility_checker.html"), "r", encoding="utf-8") as f:
            tmpl = f.read()
        self.assertIn("official_notice", tmpl)
        self.assertIn("last_updated", tmpl)
        self.assertIn("eligibilityCheckerForm", tmpl)

        with open(os.path.join(REPO_ROOT, "routes", "jobs.py"), "r", encoding="utf-8") as f:
            routes_src = f.read()
        self.assertIn("/eligibility-checker", routes_src)
        self.assertIn("/api/eligibility-checker/evaluate", routes_src)


if __name__ == "__main__":
    unittest.main()
