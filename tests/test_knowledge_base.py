from pathlib import Path
import unittest

from utils.knowledge_base_service import (
    answer_from_knowledge_base,
    list_knowledge_base_documents,
    retrieve_relevant_passages,
)


REPO_ROOT = Path(__file__).resolve().parent.parent


class KnowledgeBaseTests(unittest.TestCase):
    def test_knowledge_base_documents_exist(self):
        docs = list_knowledge_base_documents()
        sources = {d["source"] for d in docs}
        self.assertTrue(
            {
                "placement_process.md",
                "dress_code_and_etiquette.md",
                "required_documents.md",
            }.issubset(sources)
        )

    def test_unanswerable_question_returns_not_found_without_calling_provider(self):
        called = False

        def fake_provider(question, passages):
            nonlocal called
            called = True
            return "Should never be called"

        res = answer_from_knowledge_base(
            "What is the weather forecast on Mars tomorrow?",
            provider=fake_provider,
        )
        self.assertFalse(res["found"])
        self.assertFalse(called)
        self.assertEqual(res["citations"], [])
        self.assertIn("no answer was found", res["answer"].lower())

    def test_answers_cite_sources_and_fake_provider_receives_only_retrieved_passages(self):
        received_passages = []

        def fake_provider(question, passages):
            received_passages.extend(passages)
            return f"Based on KB: {passages[0]['content']}"

        res = answer_from_knowledge_base(
            "What is the formal dress code for campus interviews?",
            provider=fake_provider,
        )
        self.assertTrue(res["found"])
        self.assertGreaterEqual(len(received_passages), 1)
        self.assertEqual(received_passages[0]["source"], "dress_code_and_etiquette.md")
        self.assertIn("formal", res["answer"].lower())
        cited_sources = {c["source"] for c in res["citations"]}
        self.assertIn("dress_code_and_etiquette.md", cited_sources)
        self.assertNotIn("required_documents.md", cited_sources)

    def test_required_documents_retrieval_and_citation(self):
        res = answer_from_knowledge_base("Which printed documents and ID card should I carry?")
        self.assertTrue(res["found"])
        cited_sources = {c["source"] for c in res["citations"]}
        self.assertIn("required_documents.md", cited_sources)

    def test_guide_ui_and_routes_exist(self):
        guide = REPO_ROOT / "docs" / "KNOWLEDGE_BASE_GUIDE.md"
        self.assertTrue(guide.is_file())
        self.assertIn("data/knowledge_base/", guide.read_text(encoding="utf-8"))

        template = (REPO_ROOT / "templates" / "knowledge_base.html").read_text(encoding="utf-8")
        self.assertIn('id="kbAskForm"', template)
        self.assertIn('id="kbCitationsWrap"', template)

        analysis_py = (REPO_ROOT / "routes" / "analysis.py").read_text(encoding="utf-8")
        self.assertIn("/knowledge-base", analysis_py)
        self.assertIn("/api/knowledge-base/ask", analysis_py)


if __name__ == "__main__":
    unittest.main()
