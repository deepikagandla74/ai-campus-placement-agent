"""
Unit tests for the placement-day document checklist service, data file,
session persistence, custom items, and printable template/routes.
"""

import json
import os
import unittest

from utils.document_checklist_service import (
    DEFAULT_DATA_PATH,
    add_custom_document_item,
    get_document_checklist,
    load_default_document_checklist,
    remove_custom_document_item,
    reset_document_checklist,
    toggle_document_item,
)

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestDocumentChecklistService(unittest.TestCase):
    def test_default_list_comes_from_data_file_and_covers_core_documents(self):
        self.assertTrue(os.path.exists(DEFAULT_DATA_PATH))
        with open(DEFAULT_DATA_PATH, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
        self.assertIn("categories", raw)

        categories = load_default_document_checklist()
        all_text = " ".join(
            item["text"].lower()
            for cat in categories
            for item in cat["items"]
        )
        for keyword in ("marksheet", "id", "passport", "resume", "certificate", "offer letter"):
            self.assertIn(keyword, all_text)

    def test_ticks_persist_during_session(self):
        session_store = {}
        initial = get_document_checklist(session_store)
        first_id = initial["categories"][0]["items"][0]["id"]
        self.assertEqual(initial["completed_count"], 0)

        updated = toggle_document_item(session_store, first_id, True)
        self.assertEqual(updated["completed_count"], 1)

        reloaded = get_document_checklist(session_store)
        self.assertEqual(reloaded["completed_count"], 1)
        first_item = reloaded["categories"][0]["items"][0]
        self.assertTrue(first_item["completed"])

        unticked = toggle_document_item(session_store, first_id, False)
        self.assertEqual(unticked["completed_count"], 0)

    def test_custom_items_can_be_added_ticked_and_removed(self):
        session_store = {}
        new_item, after_add = add_custom_document_item(
            session_store,
            "Signed NDA printout",
            category_key="custom",
        )
        self.assertIsNotNone(new_item)
        self.assertTrue(new_item["is_custom"])
        custom_ids = [
            item["id"]
            for cat in after_add["categories"]
            for item in cat["items"]
            if item["is_custom"]
        ]
        self.assertIn(new_item["id"], custom_ids)

        after_tick = toggle_document_item(session_store, new_item["id"], True)
        self.assertEqual(after_tick["completed_count"], 1)

        removed, after_remove = remove_custom_document_item(session_store, new_item["id"])
        self.assertTrue(removed)
        remaining_ids = [
            item["id"]
            for cat in after_remove["categories"]
            for item in cat["items"]
        ]
        self.assertNotIn(new_item["id"], remaining_ids)
        self.assertEqual(after_remove["completed_count"], 0)

    def test_reset_clears_session_ticks_and_custom_items(self):
        session_store = {}
        initial = get_document_checklist(session_store)
        first_id = initial["categories"][0]["items"][0]["id"]
        toggle_document_item(session_store, first_id, True)
        add_custom_document_item(session_store, "Extra portfolio folder")

        after_reset = reset_document_checklist(session_store)
        self.assertEqual(after_reset["completed_count"], 0)
        self.assertEqual(after_reset["total_count"], initial["total_count"])

    def test_printable_template_and_routes_exist(self):
        with open(os.path.join(REPO_ROOT, "templates", "document_checklist.html"), "r", encoding="utf-8") as f:
            tmpl = f.read()
        self.assertIn("@media print", tmpl)
        self.assertIn("btnPrintDocumentChecklist", tmpl)
        self.assertIn("window.print()", tmpl)
        self.assertIn("addCustomDocForm", tmpl)

        with open(os.path.join(REPO_ROOT, "routes", "tracker.py"), "r", encoding="utf-8") as f:
            routes_src = f.read()
        for route in (
            "/document-checklist",
            "/api/document-checklist/toggle",
            "/api/document-checklist/item",
            "/api/document-checklist/reset",
        ):
            self.assertIn(route, routes_src)


if __name__ == "__main__":
    unittest.main()
