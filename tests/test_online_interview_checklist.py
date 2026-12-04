import json
from pathlib import Path
import tempfile
import unittest

from utils.online_interview_checklist_service import (
    build_printable_checklist,
    load_online_interview_content,
)


REPO_ROOT = Path(__file__).resolve().parent.parent


class OnlineInterviewChecklistTests(unittest.TestCase):
    def test_data_file_contains_all_required_checklist_and_etiquette_topics(self):
        content = load_online_interview_content()
        group_ids = {g["id"] for g in content["checklist_groups"]}
        self.assertEqual(group_ids, {"day_before", "hour_before"})

        all_topics = " ".join(
            f"{item['topic']} {item['label']}".lower()
            for grp in content["checklist_groups"]
            for item in grp["items"]
        )
        for required_topic in (
            "internet",
            "charger",
            "camera angle",
            "lighting",
            "background",
            "audio",
            "dress",
            "documents",
        ):
            self.assertIn(required_topic, all_topics)

        etiquette_ids = {sec["id"] for sec in content["etiquette_guide"]}
        self.assertEqual(etiquette_ids, {"joining", "speaking", "technical_problems", "closing"})

    def test_all_content_comes_from_data_file(self):
        custom_data = {
            "title": "Translated Title",
            "subtitle": "Translated Subtitle",
            "checklist_groups": [
                {
                    "id": "day_before",
                    "title": "Translated Day Before",
                    "items": [{"id": "c1", "topic": "CustomTopic", "label": "CustomLabel"}],
                }
            ],
            "etiquette_guide": [
                {"id": "joining", "title": "Translated Joining", "tips": ["CustomTip"]}
            ],
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            custom_path = Path(tmpdir) / "checklist.json"
            custom_path.write_text(json.dumps(custom_data), encoding="utf-8")

            loaded = load_online_interview_content(data_path=custom_path)
            self.assertEqual(loaded["title"], "Translated Title")
            self.assertEqual(loaded["checklist_groups"][0]["items"][0]["label"], "CustomLabel")
            self.assertEqual(loaded["etiquette_guide"][0]["tips"], ["CustomTip"])

    def test_printable_version_shows_only_unticked_items(self):
        ticked = ["db_internet", "db_charger"]
        printable = build_printable_checklist(ticked_ids=ticked, only_unticked=True)

        remaining_ids = {
            item["id"]
            for grp in printable["groups"]
            for item in grp["items"]
        }
        self.assertNotIn("db_internet", remaining_ids)
        self.assertNotIn("db_charger", remaining_ids)
        self.assertIn("db_camera", remaining_ids)
        self.assertIn("Camera Angle", printable["printable_html"])
        self.assertNotIn("Test primary Wi-Fi speed", printable["printable_html"])

    def test_ui_session_persistence_and_routes_exist(self):
        template = (REPO_ROOT / "templates" / "online_interview_checklist.html").read_text(encoding="utf-8")
        self.assertIn("sessionStorage", template)
        self.assertIn("/api/online-interview-checklist/ticks", template)
        self.assertIn("/online-interview-checklist/printable", template)
        self.assertIn("content.checklist_groups", template)
        self.assertIn("content.etiquette_guide", template)

        interview_py = (REPO_ROOT / "routes" / "interview.py").read_text(encoding="utf-8")
        self.assertIn("/online-interview-checklist", interview_py)
        self.assertIn("online_interview_ticks", interview_py)
        self.assertIn("/online-interview-checklist/printable", interview_py)


if __name__ == "__main__":
    unittest.main()
