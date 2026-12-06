"""
Unit tests for the Referral Tracker service and UI:
- Entry validation (contact name, relationship, company, date, status)
- Date-based follow-up highlighting
- JSON export and import round-trip
- Invalid import rejected without losing existing data
- Route and local-device template wiring
"""

from datetime import date
import os
import unittest

from utils.referral_log_service import (
    export_referrals_json,
    import_referrals_json,
    is_followup_due,
    validate_referral_entry,
)

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestReferralLogService(unittest.TestCase):
    def test_validate_entry_accepts_allowed_statuses(self):
        for status in ("drafted", "sent", "replied", "referred"):
            ok, normalized, err = validate_referral_entry({
                "contact_name": "Priya Sharma",
                "relationship": "Alumni",
                "company": "Acme Corp",
                "date_contacted": "2026-09-01",
                "status": status,
            })
            self.assertTrue(ok, err)
            self.assertEqual(normalized["status"], status)

        bad_ok, _, bad_err = validate_referral_entry({
            "contact_name": "Priya",
            "relationship": "Alumni",
            "company": "Acme",
            "date_contacted": "2026-09-01",
            "status": "unknown_status",
        })
        self.assertFalse(bad_ok)
        self.assertIn("Invalid status", bad_err)

    def test_followups_highlighted_correctly_based_on_dates(self):
        today = date(2026, 9, 10)
        sent_8_days_ago = {"date_contacted": "2026-09-02", "status": "sent"}
        sent_3_days_ago = {"date_contacted": "2026-09-07", "status": "sent"}
        replied_15_days_ago = {"date_contacted": "2026-08-26", "status": "replied"}
        referred_15_days_ago = {"date_contacted": "2026-08-26", "status": "referred"}

        self.assertTrue(is_followup_due(sent_8_days_ago, followup_days=7, today=today))
        self.assertFalse(is_followup_due(sent_3_days_ago, followup_days=7, today=today))
        self.assertTrue(is_followup_due(sent_3_days_ago, followup_days=3, today=today))
        self.assertFalse(is_followup_due(replied_15_days_ago, followup_days=7, today=today))
        self.assertFalse(is_followup_due(referred_15_days_ago, followup_days=7, today=today))

    def test_export_and_import_round_trip(self):
        entries = [
            {
                "id": "ref_1",
                "contact_name": "Rohan Verma",
                "relationship": "Senior",
                "company": "Microsoft",
                "date_contacted": "2026-09-01",
                "status": "sent",
                "notes": "Sent resume for SDE-1",
            }
        ]
        exported = export_referrals_json(entries, followup_days=5)
        ok, imported, days, err = import_referrals_json(exported, existing_entries=[])
        self.assertTrue(ok, err)
        self.assertEqual(days, 5)
        self.assertEqual(len(imported), 1)
        self.assertEqual(imported[0]["contact_name"], "Rohan Verma")

    def test_invalid_import_is_rejected_without_losing_existing_data(self):
        existing = [
            {
                "id": "ref_keep",
                "contact_name": "Ananya Rao",
                "relationship": "Recruiter",
                "company": "Google",
                "date_contacted": "2026-09-05",
                "status": "replied",
                "notes": "",
            }
        ]

        # Malformed JSON
        ok1, after1, _, err1 = import_referrals_json("{not valid json", existing)
        self.assertFalse(ok1)
        self.assertIn("Invalid JSON", err1)
        self.assertEqual(after1, existing)

        # Valid JSON but invalid entry (bad date)
        bad_payload = '{"entries": [{"contact_name": "X", "relationship": "Peer", "company": "Y", "date_contacted": "bad-date", "status": "sent"}]}'
        ok2, after2, _, err2 = import_referrals_json(bad_payload, existing)
        self.assertFalse(ok2)
        self.assertIn("Invalid date_contacted", err2)
        self.assertEqual(after2, existing)

    def test_route_and_template_have_local_storage_edit_delete_and_import_export(self):
        with open(os.path.join(REPO_ROOT, "routes", "tracker.py"), "r", encoding="utf-8") as f:
            tracker_src = f.read()
        self.assertIn("/referral-tracker", tracker_src)

        with open(os.path.join(REPO_ROOT, "templates", "referral_tracker.html"), "r", encoding="utf-8") as f:
            tmpl = f.read()
        for token in (
            "localStorage",
            "btnExportReferralsJson",
            "importReferralsFile",
            "followupDaysInput",
            "Follow-up Due",
            "Edit Referral Contact",
        ):
            self.assertIn(token, tmpl)


if __name__ == "__main__":
    unittest.main()
