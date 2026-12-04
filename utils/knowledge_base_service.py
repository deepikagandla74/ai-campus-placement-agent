"""Markdown knowledge base retrieval and citation-grounded Q&A service."""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any, Callable, Dict, List, Optional, Set


DEFAULT_KB_DIR = Path(__file__).resolve().parent.parent / "data" / "knowledge_base"

_STOPWORDS: Set[str] = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does",
    "for", "from", "how", "i", "in", "is", "it", "my", "of", "on", "or",
    "should", "that", "the", "this", "to", "what", "when", "where", "which",
    "who", "why", "will", "with", "you", "your",
}


def _tokenize(text: str) -> Set[str]:
    tokens = re.findall(r"[a-z0-9]{2,}", (text or "").lower())
    return {t for t in tokens if t not in _STOPWORDS}


def load_knowledge_base_passages(kb_dir: Optional[Path] = None) -> List[Dict[str, Any]]:
    """
    Load all Markdown documents in ``kb_dir`` and split them into section passages.
    """
    directory = Path(kb_dir) if kb_dir else DEFAULT_KB_DIR
    if not directory.is_dir():
        return []

    passages: List[Dict[str, Any]] = []
    for md_path in sorted(directory.glob("*.md")):
        raw = md_path.read_text(encoding="utf-8")
        doc_title = md_path.stem.replace("_", " ").title()
        current_heading = doc_title
        current_lines: List[str] = []

        for raw_line in raw.splitlines():
            line = raw_line.strip()
            if line.startswith("# "):
                doc_title = line[2:].strip() or doc_title
                current_heading = doc_title
            elif line.startswith("## ") or line.startswith("### "):
                if current_lines:
                    content = " ".join(current_lines).strip()
                    if content:
                        passages.append({
                            "source": md_path.name,
                            "title": doc_title,
                            "heading": current_heading,
                            "content": content,
                        })
                    current_lines = []
                current_heading = line.lstrip("#").strip() or doc_title
            elif line:
                current_lines.append(line)

        if current_lines:
            content = " ".join(current_lines).strip()
            if content:
                passages.append({
                    "source": md_path.name,
                    "title": doc_title,
                    "heading": current_heading,
                    "content": content,
                })

    return passages


def list_knowledge_base_documents(kb_dir: Optional[Path] = None) -> List[Dict[str, str]]:
    """Return metadata for each Markdown document in the knowledge base."""
    directory = Path(kb_dir) if kb_dir else DEFAULT_KB_DIR
    if not directory.is_dir():
        return []
    docs: List[Dict[str, str]] = []
    for md_path in sorted(directory.glob("*.md")):
        first_line = next(
            (ln.strip() for ln in md_path.read_text(encoding="utf-8").splitlines() if ln.strip()),
            md_path.stem,
        )
        title = first_line[2:].strip() if first_line.startswith("# ") else md_path.stem.replace("_", " ").title()
        docs.append({"source": md_path.name, "title": title})
    return docs


def retrieve_relevant_passages(
    question: str,
    *,
    kb_dir: Optional[Path] = None,
    top_k: int = 3,
    min_score: int = 1,
) -> List[Dict[str, Any]]:
    """
    Retrieve the top ``top_k`` passages matching meaningful tokens in ``question``.
    """
    query_tokens = _tokenize(question)
    if not query_tokens:
        return []

    scored: List[Dict[str, Any]] = []
    for passage in load_knowledge_base_passages(kb_dir=kb_dir):
        heading_tokens = _tokenize(f"{passage['title']} {passage['heading']}")
        body_tokens = _tokenize(passage["content"])
        body_overlap = len(query_tokens & body_tokens)
        heading_overlap = len(query_tokens & heading_tokens)
        score = body_overlap + (heading_overlap * 2)
        if score >= min_score:
            scored.append({**passage, "score": score})

    scored.sort(key=lambda item: (-item["score"], item["source"], item["heading"]))
    return scored[:top_k]


def answer_from_knowledge_base(
    question: str,
    *,
    provider: Optional[Callable[[str, List[Dict[str, Any]]], str]] = None,
    kb_dir: Optional[Path] = None,
    top_k: int = 3,
) -> Dict[str, Any]:
    """
    Answer ``question`` using ONLY passages retrieved from the Markdown knowledge base.

    If no relevant passages are found, returns ``found=False`` with a clear not-found
    message instead of guessing or invoking the provider.
    """
    clean_q = (question or "").strip()
    if not clean_q:
        return {
            "found": False,
            "answer": "Please enter a question to search the placement knowledge base.",
            "citations": [],
            "passages": [],
        }

    passages = retrieve_relevant_passages(clean_q, kb_dir=kb_dir, top_k=top_k)
    if not passages:
        return {
            "found": False,
            "answer": (
                "No answer was found in the placement knowledge base for that question. "
                "Please check with your campus placement cell."
            ),
            "citations": [],
            "passages": [],
        }

    citations: List[Dict[str, str]] = []
    seen_citations = set()
    for p in passages:
        key = (p["source"], p["heading"])
        if key not in seen_citations:
            seen_citations.add(key)
            citations.append({
                "source": p["source"],
                "title": p["title"],
                "heading": p["heading"],
            })

    if provider is not None:
        answer_text = (provider(clean_q, passages) or "").strip()
        if not answer_text:
            return {
                "found": False,
                "answer": (
                    "No answer was found in the placement knowledge base for that question. "
                    "Please check with your campus placement cell."
                ),
                "citations": [],
                "passages": passages,
            }
    else:
        answer_text = " ".join(p["content"] for p in passages[:2])

    return {
        "found": True,
        "answer": answer_text,
        "citations": citations,
        "passages": passages,
    }
