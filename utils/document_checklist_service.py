"""
Document Checklist Service (utils/document_checklist_service.py)
================================================================
Loads the default placement-day document checklist from data/document_checklist.json
and persists student ticks and custom items in the active session.
"""

import json
import os
import uuid
from typing import Any, Dict, List, MutableMapping, Optional, Tuple

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DATA_PATH = os.path.join(BASE_DIR, "data", "document_checklist.json")
SESSION_STATE_KEY = "document_checklist_state"


def load_default_document_checklist(data_path: Optional[str] = None) -> List[Dict[str, Any]]:
    """Load default document checklist categories and items from JSON data file."""
    target_path = data_path or DEFAULT_DATA_PATH
    with open(target_path, "r", encoding="utf-8") as fh:
        payload = json.load(fh)
    categories = payload.get("categories") or []
    result: List[Dict[str, Any]] = []
    for cat in categories:
        items = []
        for item in cat.get("items") or []:
            items.append({
                "id": str(item["id"]),
                "text": str(item["text"]),
                "note": str(item.get("note") or ""),
                "completed": False,
                "is_custom": False,
            })
        result.append({
            "key": str(cat["key"]),
            "title": str(cat["title"]),
            "icon": str(cat.get("icon") or "fa-file"),
            "items": items,
        })
    return result


def _ensure_session_state(session_store: MutableMapping[str, Any]) -> Dict[str, Any]:
    raw = session_store.get(SESSION_STATE_KEY)
    if not isinstance(raw, dict):
        raw = {"checked_ids": [], "custom_items": []}
    checked_ids = [str(x) for x in (raw.get("checked_ids") or []) if x]
    custom_items = [
        dict(item)
        for item in (raw.get("custom_items") or [])
        if isinstance(item, dict) and item.get("id") and item.get("text")
    ]
    state = {"checked_ids": checked_ids, "custom_items": custom_items}
    session_store[SESSION_STATE_KEY] = state
    return state


def _save_session_state(session_store: MutableMapping[str, Any], state: Dict[str, Any]) -> None:
    session_store[SESSION_STATE_KEY] = {
        "checked_ids": list(state["checked_ids"]),
        "custom_items": list(state["custom_items"]),
    }
    if hasattr(session_store, "modified"):
        session_store.modified = True


def get_document_checklist(
    session_store: MutableMapping[str, Any],
    data_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Return merged default + custom document checklist with session tick state."""
    categories = load_default_document_checklist(data_path=data_path)
    state = _ensure_session_state(session_store)
    checked_set = set(state["checked_ids"])

    category_map = {cat["key"]: cat for cat in categories}
    custom_bucket: List[Dict[str, Any]] = []

    for cat in categories:
        for item in cat["items"]:
            item["completed"] = item["id"] in checked_set

    for custom in state["custom_items"]:
        entry = {
            "id": str(custom["id"]),
            "text": str(custom["text"]),
            "note": str(custom.get("note") or ""),
            "completed": str(custom["id"]) in checked_set,
            "is_custom": True,
            "category": str(custom.get("category") or "custom"),
        }
        cat_key = entry["category"]
        if cat_key in category_map:
            category_map[cat_key]["items"].append(entry)
        else:
            custom_bucket.append(entry)

    if custom_bucket:
        categories.append({
            "key": "custom",
            "title": "Your Custom Documents",
            "icon": "fa-list-check",
            "items": custom_bucket,
        })

    total_count = sum(len(cat["items"]) for cat in categories)
    completed_count = sum(
        1 for cat in categories for item in cat["items"] if item["completed"]
    )
    progress_percent = int(round((completed_count / total_count) * 100)) if total_count else 0

    return {
        "categories": categories,
        "total_count": total_count,
        "completed_count": completed_count,
        "progress_percent": progress_percent,
    }


def toggle_document_item(
    session_store: MutableMapping[str, Any],
    item_id: str,
    completed: bool,
    data_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Persist tick/untick state for a default or custom document item in session."""
    state = _ensure_session_state(session_store)
    checked_set = set(state["checked_ids"])
    clean_id = (item_id or "").strip()
    if clean_id:
        if completed:
            checked_set.add(clean_id)
        else:
            checked_set.discard(clean_id)
        state["checked_ids"] = sorted(checked_set)
        _save_session_state(session_store, state)
    return get_document_checklist(session_store, data_path=data_path)


def add_custom_document_item(
    session_store: MutableMapping[str, Any],
    text: str,
    category_key: str = "custom",
    data_path: Optional[str] = None,
) -> Tuple[Optional[Dict[str, Any]], Dict[str, Any]]:
    """Add a custom document item to the session checklist."""
    clean_text = (text or "").strip()
    if not clean_text:
        return None, get_document_checklist(session_store, data_path=data_path)

    clean_text = clean_text[:200]
    state = _ensure_session_state(session_store)
    new_item = {
        "id": f"custom_doc_{uuid.uuid4().hex[:10]}",
        "text": clean_text,
        "note": "Added by you for this session",
        "category": (category_key or "custom").strip() or "custom",
        "is_custom": True,
        "completed": False,
    }
    state["custom_items"].append(new_item)
    _save_session_state(session_store, state)
    return new_item, get_document_checklist(session_store, data_path=data_path)


def remove_custom_document_item(
    session_store: MutableMapping[str, Any],
    item_id: str,
    data_path: Optional[str] = None,
) -> Tuple[bool, Dict[str, Any]]:
    """Remove a custom document item (and its tick) from the session checklist."""
    clean_id = (item_id or "").strip()
    state = _ensure_session_state(session_store)
    before_len = len(state["custom_items"])
    state["custom_items"] = [
        item for item in state["custom_items"] if str(item.get("id")) != clean_id
    ]
    removed = len(state["custom_items"]) < before_len
    if removed:
        state["checked_ids"] = [x for x in state["checked_ids"] if x != clean_id]
        _save_session_state(session_store, state)
    return removed, get_document_checklist(session_store, data_path=data_path)


def reset_document_checklist(
    session_store: MutableMapping[str, Any],
    data_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Clear all ticks and custom items in the current session."""
    _save_session_state(session_store, {"checked_ids": [], "custom_items": []})
    return get_document_checklist(session_store, data_path=data_path)
