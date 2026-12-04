from pathlib import Path
import unittest

from utils.interview_question_journal import (
    compute_journal_patterns,
    convert_entry_to_practice_items,
    create_journal_entry,
    delete_journal_entry,
    export_journal_json,
    import_journal_json,
    update_journal_entry,
)


REPO_ROOT = Path(__file__).resolve().parent.parent


class InterviewQuestionJournalTests(unittest.TestCase):
    def test_create_edit_and_delete_entries(self):
        state = {"entries": [], "practice_items": []}
        created = create_journal_entry(
            state,
            company="Flipkart",
            role="SDE Intern",
            round_type="Technical",
            questions=["Explain SQL indexing", "Reverse a linked list"],
            answer_quality="struggled",
            answer_notes="Forgot edge case on empty list",
            outcome="rejected",
        )
        self.assertTrue(created["success"])
        entry_id = created["entry"]["id"]
        self.assertEqual(len(state["entries"]), 1)

        edited = update_journal_entry(
            state,
            entry_id,
            {"answer_quality": "okay", "outcome": "passed", "company": "Flipkart Labs"},
        )
        self.assertTrue(edited["success"])
        self.assertEqual(state["entries"][0]["company"], "Flipkart Labs")
        self.assertEqual(state["entries"][0]["outcome"], "passed")

        deleted = delete_journal_entry(state, entry_id)
        self.assertTrue(deleted["success"])
        self.assertEqual(state["entries"], [])

    def test_patterns_computed_from_entries(self):
        state = {"entries": [], "practice_items": []}
        create_journal_entry(
            state,
            company="Amazon",
            role="SDE-1",
            round_type="Technical",
            questions=["Implement binary search on rotated array", "Explain SQL joins"],
            answer_quality="struggled",
            outcome="rejected",
        )
        create_journal_entry(
            state,
            company="Google",
            role="SWE",
            round_type="Coding",
            questions=["Dynamic programming knapsack problem"],
            answer_quality="strong",
            outcome="passed",
        )
        patterns = compute_journal_patterns(state["entries"])
        self.assertEqual(patterns["total_entries"], 2)
        self.assertEqual(patterns["total_questions"], 3)
        self.assertEqual(patterns["common_topics"][0]["topic"], "DSA & Algorithms")
        self.assertEqual(patterns["common_topics"][0]["count"], 2)
        self.assertEqual(patterns["struggled_rounds"][0]["round_type"], "Technical")
        self.assertEqual(patterns["struggled_rounds"][0]["struggled_count"], 1)

    def test_convert_logged_questions_to_practice_items(self):
        state = {"entries": [], "practice_items": []}
        created = create_journal_entry(
            state,
            company="Razorpay",
            role="Backend Engineer",
            round_type="System Design",
            questions=["Design a rate limiter with Redis", "Explain database sharding"],
            answer_quality="okay",
            outcome="pending",
        )
        entry_id = created["entry"]["id"]
        res = convert_entry_to_practice_items(state, entry_id)
        self.assertTrue(res["success"])
        self.assertEqual(res["created_count"], 2)
        self.assertEqual(len(state["practice_items"]), 2)

        # Converting again does not duplicate
        res2 = convert_entry_to_practice_items(state, entry_id)
        self.assertEqual(res2["created_count"], 0)

    def test_export_and_invalid_import_preserves_existing_data(self):
        state = {"entries": [], "practice_items": []}
        create_journal_entry(
            state,
            company="Microsoft",
            role="SWE",
            round_type="HR",
            questions=["Tell me about a time you handled a conflict"],
            answer_quality="strong",
            outcome="offer",
        )
        exported = export_journal_json(state)

        # Invalid JSON must be rejected without losing existing entries
        bad_json_res = import_journal_json(state, "{not valid json")
        self.assertFalse(bad_json_res["success"])
        self.assertEqual(len(bad_json_res["state"]["entries"]), 1)
        self.assertEqual(bad_json_res["state"]["entries"][0]["company"], "Microsoft")

        # Malformed entry schema must be rejected without losing existing entries
        bad_schema_res = import_journal_json(state, '{"entries": [{"company": "MissingFields"}]}')
        self.assertFalse(bad_schema_res["success"])
        self.assertEqual(len(bad_schema_res["state"]["entries"]), 1)

        # Valid export re-imports cleanly
        good_res = import_journal_json({"entries": [], "practice_items": []}, exported)
        self.assertTrue(good_res["success"])
        self.assertEqual(good_res["imported_count"], 1)
        self.assertEqual(good_res["state"]["entries"][0]["company"], "Microsoft")

    def test_ui_and_routes_exist(self):
        template = (REPO_ROOT / "templates" / "interview_journal.html").read_text(encoding="utf-8")
        for needle in [
            "localStorage",
            'id="journalEntryForm"',
            'id="btnExportJournalJson"',
            'id="importJournalFileInput"',
            'id="journalPatternsCard"',
            'id="journalPracticeCard"',
        ]:
            self.assertIn(needle, template)

        interview_py = (REPO_ROOT / "routes" / "interview.py").read_text(encoding="utf-8")
        self.assertIn("/interview-journal", interview_py)
        self.assertIn("/api/interview-journal/patterns", interview_py)


if __name__ == "__main__":
    unittest.main()
