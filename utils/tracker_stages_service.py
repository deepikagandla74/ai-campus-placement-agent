"""
Custom Application Tracker Stages Service (utils/tracker_stages_service.py)
===========================================================================
Allows students to create, rename, reorder, and remove custom hiring pipeline
stages while preserving compatibility with default stages (#1041).
"""

import uuid
from typing import Any, Dict, List, Optional

DEFAULT_STAGES: List[Dict[str, Any]] = [
    {"id": "saved", "name": "Saved", "order": 1, "is_default": True},
    {"id": "applied", "name": "Applied", "order": 2, "is_default": True},
    {"id": "assessment", "name": "Online Assessment", "order": 3, "is_default": True},
    {"id": "interview", "name": "Interview", "order": 4, "is_default": True},
    {"id": "offer", "name": "Offer", "order": 5, "is_default": True},
    {"id": "rejected", "name": "Rejected", "order": 6, "is_default": True},
]

_STUDENT_STAGES: Dict[str, List[Dict[str, Any]]] = {}


def get_student_stages(student_id: str) -> Dict[str, Any]:
    if student_id not in _STUDENT_STAGES:
        _STUDENT_STAGES[student_id] = [s.copy() for s in DEFAULT_STAGES]
    stages = sorted(_STUDENT_STAGES[student_id], key=lambda x: x["order"])
    return {"success": True, "student_id": student_id, "stages": stages}


def add_custom_stage(student_id: str, name: str, order: Optional[int] = None) -> Dict[str, Any]:
    if not name or not name.strip():
        return {"success": False, "error": "Stage name is required."}
    stages = get_student_stages(student_id)["stages"]
    clean_name = name.strip()
    if any(s["name"].lower() == clean_name.lower() for s in stages):
        return {"success": False, "error": f"Stage '{clean_name}' already exists."}

    new_order = order if order is not None else (max((s["order"] for s in stages), default=0) + 1)
    stage = {
        "id": f"stage_{uuid.uuid4().hex[:8]}",
        "name": clean_name,
        "order": int(new_order),
        "is_default": False,
    }
    _STUDENT_STAGES[student_id].append(stage)
    return {"success": True, "stage": stage, "stages": get_student_stages(student_id)["stages"]}


def rename_stage(student_id: str, stage_id: str, new_name: str) -> Dict[str, Any]:
    if not new_name or not new_name.strip():
        return {"success": False, "error": "New stage name is required."}
    stages = get_student_stages(student_id)["stages"]
    for s in stages:
        if s["id"] == stage_id:
            s["name"] = new_name.strip()
            return {"success": True, "stage": s, "stages": stages}
    return {"success": False, "error": f"Stage '{stage_id}' not found."}


def reorder_stages(student_id: str, ordered_stage_ids: List[str]) -> Dict[str, Any]:
    stages = get_student_stages(student_id)["stages"]
    stage_map = {s["id"]: s for s in stages}
    new_list: List[Dict[str, Any]] = []
    idx = 1
    for sid in ordered_stage_ids:
        if sid in stage_map:
            item = stage_map.pop(sid)
            item["order"] = idx
            new_list.append(item)
            idx += 1
    for remaining in sorted(stage_map.values(), key=lambda x: x["order"]):
        remaining["order"] = idx
        new_list.append(remaining)
        idx += 1
    _STUDENT_STAGES[student_id] = new_list
    return {"success": True, "stages": new_list}


def remove_stage(student_id: str, stage_id: str) -> Dict[str, Any]:
    stages = get_student_stages(student_id)["stages"]
    for i, s in enumerate(stages):
        if s["id"] == stage_id:
            removed = stages.pop(i)
            _STUDENT_STAGES[student_id] = stages
            return {"success": True, "removed": removed, "stages": stages}
    return {"success": False, "error": f"Stage '{stage_id}' not found."}
