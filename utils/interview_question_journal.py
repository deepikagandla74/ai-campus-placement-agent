"""Post-interview question journal with pattern analysis, practice conversion, and safe JSON export/import."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import json
import re
from typing import Any, Dict, List, Optional, Tuple
import uuid


VALID_ANSWER_QUALITIES = frozenset({"strong", "okay", "struggled"})
VALID_OUTCOMES = frozenset({"passed", "rejected", "pending", "offer"})

TOPIC_KEYWORDS: Dict[str, Tuple[str, ...]] = {
    "DSA & Algorithms": ("array", "tree", "graph", "dp", "dynamic programming", "linked list", "sorting", "binary search", "recursion", "hash", "stack", "queue", "dsa", "algorithm", "complexity"),
    "Databases & SQL": ("sql", "database", "join", "index", "normalization", "acid", "transaction", "postgres", "mysql", "mongodb", "nosql"),
    "System Design": ("system design", "scalability", "load balancer", "cache", "redis", "microservice", "rate limit", "sharding", "kafka", "architecture"),
    "OOP & Core CS": ("oop", "polymorphism", "inheritance", "os", "operating system", "deadlock", "thread", "process", "tcp", "udp", "http", "networking"),
    "Web & Backend": ("api", "rest", "flask", "django", "react", "javascript", "node", "python", "java", "authentication", "jwt"),
    "Behavioral & HR": ("conflict", "team", "weakness", "strength", "challenge", "leadership", "why ", "tell me about", "mistake", "feedback"),
}


def _normalize_questions(questions: Any) -> List[str]:
    if isinstance(questions, str):
        return [q.strip().lstrip("-•* ").strip() for q in questions.splitlines() if q.strip()]
    if isinstance(questions, list):
        return [str(q).strip() for q in questions if str(q).strip()]
    return []


def infer_question_topics(questions: List[str], explicit_topics: Optional[List[str]] = None) -> List[str]:
    """Infer topic tags from logged question text, merged with any explicit topics."""
    found: List[str] = []
    seen = set()
    for t in (explicit_topics or []):
        clean = str(t).strip()
        if clean and clean.lower() not in seen:
            seen.add(clean.lower())
            found.append(clean)

    combined = " ".join(questions).lower()
    for topic, keywords in TOPIC_KEYWORDS.items():
        if any(kw in combined for kw in keywords):
            if topic.lower() not in seen:
                seen.add(topic.lower())
                found.append(topic)

    if not found and questions:
        found.append("General")
    return found


def create_journal_entry(
    state: Dict[str, Any],
    *,
    company: str,
    role: str,
    round_type: str,
    questions: Any,
    answer_quality: str = "okay",
    answer_notes: str = "",
    outcome: str = "pending",
    topics: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Add a new interview log entry to ``state``."""
    clean_company = (company or "").strip()
    clean_role = (role or "").strip()
    clean_round = (round_type or "").strip()
    q_list = _normalize_questions(questions)

    if not clean_company or not clean_role or not clean_round:
        return {"success": False, "error": "Company, role, and round type are required."}
    if not q_list:
        return {"success": False, "error": "Please log at least one interview question."}

    norm_quality = (answer_quality or "okay").strip().lower()
    if norm_quality not in VALID_ANSWER_QUALITIES:
        norm_quality = "okay"

    norm_outcome = (outcome or "pending").strip().lower()
    if norm_outcome not in VALID_OUTCOMES:
        norm_outcome = "pending"

    entry = {
        "id": f"ij_{uuid.uuid4().hex[:8]}",
        "company": clean_company,
        "role": clean_role,
        "round_type": clean_round,
        "questions": q_list,
        "topics": infer_question_topics(q_list, topics),
        "answer_quality": norm_quality,
        "answer_notes": (answer_notes or "").strip(),
        "outcome": norm_outcome,
        "logged_at": datetime.now(timezone.utc).isoformat(),
    }

    entries = state.setdefault("entries", [])
    entries.append(entry)
    return {"success": True, "entry": entry}


def update_journal_entry(
    state: Dict[str, Any],
    entry_id: str,
    updates: Dict[str, Any],
) -> Dict[str, Any]:
    """Edit an existing journal entry in-place by ``entry_id``."""
    entries = state.get("entries", [])
    target = next((e for e in entries if e.get("id") == entry_id), None)
    if not target:
        return {"success": False, "error": f"Journal entry '{entry_id}' not found."}

    if "company" in updates:
        val = str(updates["company"]).strip()
        if not val:
            return {"success": False, "error": "Company cannot be empty."}
        target["company"] = val
    if "role" in updates:
        val = str(updates["role"]).strip()
        if not val:
            return {"success": False, "error": "Role cannot be empty."}
        target["role"] = val
    if "round_type" in updates:
        val = str(updates["round_type"]).strip()
        if not val:
            return {"success": False, "error": "Round type cannot be empty."}
        target["round_type"] = val
    if "questions" in updates:
        q_list = _normalize_questions(updates["questions"])
        if not q_list:
            return {"success": False, "error": "At least one question is required."}
        target["questions"] = q_list
        target["topics"] = infer_question_topics(q_list, updates.get("topics"))
    elif "topics" in updates and isinstance(updates["topics"], list):
        target["topics"] = infer_question_topics(target.get("questions", []), updates["topics"])

    if "answer_quality" in updates:
        q_val = str(updates["answer_quality"]).strip().lower()
        if q_val in VALID_ANSWER_QUALITIES:
            target["answer_quality"] = q_val
    if "answer_notes" in updates:
        target["answer_notes"] = str(updates["answer_notes"]).strip()
    if "outcome" in updates:
        o_val = str(updates["outcome"]).strip().lower()
        if o_val in VALID_OUTCOMES:
            target["outcome"] = o_val

    target["updated_at"] = datetime.now(timezone.utc).isoformat()
    return {"success": True, "entry": target}


def delete_journal_entry(state: Dict[str, Any], entry_id: str) -> Dict[str, Any]:
    """Delete an entry (and its derived practice items) by ``entry_id``."""
    entries = state.get("entries", [])
    remaining = [e for e in entries if e.get("id") != entry_id]
    if len(remaining) == len(entries):
        return {"success": False, "error": f"Journal entry '{entry_id}' not found."}
    state["entries"] = remaining
    if isinstance(state.get("practice_items"), list):
        state["practice_items"] = [
            p for p in state["practice_items"] if p.get("source_entry_id") != entry_id
        ]
    return {"success": True, "deleted_id": entry_id}


def compute_journal_patterns(entries: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Compute common topics, struggled rounds, company frequency, and outcome breakdown."""
    topic_counts: Counter[str] = Counter()
    round_totals: Counter[str] = Counter()
    round_struggles: Counter[str] = Counter()
    company_counts: Counter[str] = Counter()
    outcome_counts: Counter[str] = Counter()
    total_questions = 0

    for entry in entries:
        company = entry.get("company", "Unknown")
        round_type = entry.get("round_type", "General")
        outcome = entry.get("outcome", "pending")
        quality = entry.get("answer_quality", "okay")
        questions = entry.get("questions") or []
        total_questions += len(questions)

        company_counts[company] += 1
        round_totals[round_type] += 1
        outcome_counts[outcome] += 1

        if quality == "struggled" or outcome == "rejected":
            round_struggles[round_type] += 1

        for topic in entry.get("topics") or infer_question_topics(questions):
            topic_counts[topic] += 1

    common_topics = [
        {"topic": topic, "count": count}
        for topic, count in topic_counts.most_common()
    ]
    struggled_rounds = [
        {
            "round_type": r_type,
            "struggled_count": s_count,
            "total_count": round_totals[r_type],
        }
        for r_type, s_count in round_struggles.most_common()
    ]
    companies = [
        {"company": comp, "count": count}
        for comp, count in company_counts.most_common()
    ]

    return {
        "total_entries": len(entries),
        "total_questions": total_questions,
        "common_topics": common_topics,
        "struggled_rounds": struggled_rounds,
        "companies": companies,
        "outcome_breakdown": dict(outcome_counts),
    }


def convert_entry_to_practice_items(
    state: Dict[str, Any],
    entry_id: str,
) -> Dict[str, Any]:
    """Turn all logged questions from ``entry_id`` into practice items."""
    entry = next((e for e in state.get("entries", []) if e.get("id") == entry_id), None)
    if not entry:
        return {"success": False, "error": f"Journal entry '{entry_id}' not found."}

    practice_items = state.setdefault("practice_items", [])
    existing_keys = {
        (p.get("source_entry_id"), p.get("question")) for p in practice_items
    }

    created: List[Dict[str, Any]] = []
    for q in entry.get("questions", []):
        if (entry_id, q) in existing_keys:
            continue
        item = {
            "id": f"prac_{uuid.uuid4().hex[:8]}",
            "source_entry_id": entry_id,
            "company": entry.get("company", ""),
            "role": entry.get("role", ""),
            "round_type": entry.get("round_type", ""),
            "question": q,
            "practiced": False,
        }
        practice_items.append(item)
        created.append(item)

    return {"success": True, "created_count": len(created), "items": created}


def export_journal_json(state: Dict[str, Any]) -> str:
    """Export the journal entries and practice items as formatted JSON."""
    payload = {
        "version": 1,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "entries": state.get("entries", []),
        "practice_items": state.get("practice_items", []),
    }
    return json.dumps(payload, indent=2)


def import_journal_json(
    existing_state: Dict[str, Any],
    raw_json: Any,
) -> Dict[str, Any]:
    """
    Validate and import a JSON journal export.

    If ``raw_json`` is malformed or fails schema validation, rejects the import
    and returns ``existing_state`` completely unchanged.
    """
    if isinstance(raw_json, str):
        try:
            parsed = json.loads(raw_json)
        except json.JSONDecodeError as exc:
            return {
                "success": False,
                "error": f"Invalid JSON file: {exc}",
                "state": existing_state,
            }
    elif isinstance(raw_json, dict):
        parsed = raw_json
    else:
        return {
            "success": False,
            "error": "Journal import must be a JSON object.",
            "state": existing_state,
        }

    if not isinstance(parsed, dict) or not isinstance(parsed.get("entries"), list):
        return {
            "success": False,
            "error": "Invalid journal format: missing 'entries' list.",
            "state": existing_state,
        }

    validated_entries: List[Dict[str, Any]] = []
    for idx, entry in enumerate(parsed["entries"]):
        if not isinstance(entry, dict):
            return {
                "success": False,
                "error": f"Invalid entry at index {idx}: expected object.",
                "state": existing_state,
            }
        company = str(entry.get("company", "")).strip()
        role = str(entry.get("role", "")).strip()
        round_type = str(entry.get("round_type", "")).strip()
        questions = _normalize_questions(entry.get("questions"))
        if not company or not role or not round_type or not questions:
            return {
                "success": False,
                "error": f"Invalid entry at index {idx}: company, role, round_type, and questions are required.",
                "state": existing_state,
            }
        validated_entries.append({
            "id": str(entry.get("id") or f"ij_{uuid.uuid4().hex[:8]}"),
            "company": company,
            "role": role,
            "round_type": round_type,
            "questions": questions,
            "topics": infer_question_topics(questions, entry.get("topics") if isinstance(entry.get("topics"), list) else None),
            "answer_quality": str(entry.get("answer_quality", "okay")).strip().lower()
            if str(entry.get("answer_quality", "")).strip().lower() in VALID_ANSWER_QUALITIES
            else "okay",
            "answer_notes": str(entry.get("answer_notes", "")).strip(),
            "outcome": str(entry.get("outcome", "pending")).strip().lower()
            if str(entry.get("outcome", "")).strip().lower() in VALID_OUTCOMES
            else "pending",
            "logged_at": str(entry.get("logged_at") or datetime.now(timezone.utc).isoformat()),
        })

    raw_practice = parsed.get("practice_items", [])
    if not isinstance(raw_practice, list):
        return {
            "success": False,
            "error": "Invalid journal format: 'practice_items' must be a list.",
            "state": existing_state,
        }

    new_state = {
        "entries": validated_entries,
        "practice_items": list(raw_practice),
    }
    return {
        "success": True,
        "imported_count": len(validated_entries),
        "state": new_state,
    }
