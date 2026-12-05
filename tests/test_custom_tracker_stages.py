"""
Tests for custom application tracker stages (Issue #1041).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.tracker_stages_service import (
    get_student_stages,
    add_custom_stage,
    rename_stage,
    reorder_stages,
    remove_stage,
)


def test_custom_stages_crud_and_reorder():
    student = "stu_1041"
    init = get_student_stages(student)
    assert init["success"] is True
    assert len(init["stages"]) >= 6

    added = add_custom_stage(student, "System Design Round")
    assert added["success"] is True
    sid = added["stage"]["id"]

    renamed = rename_stage(student, sid, "Architecture Round")
    assert renamed["success"] is True
    assert renamed["stage"]["name"] == "Architecture Round"

    reordered = reorder_stages(student, [sid, "saved", "applied"])
    assert reordered["success"] is True
    assert reordered["stages"][0]["id"] == sid

    removed = remove_stage(student, sid)
    assert removed["success"] is True
    assert all(s["id"] != sid for s in removed["stages"])
