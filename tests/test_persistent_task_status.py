"""
Tests for persistent cross-page task status (Issue #1304).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.persistent_task_status import (
    get_persistent_task_status_list,
    upsert_persistent_task_status,
)


def test_task_status_persists_with_explicit_text_and_keyboard_flag():
    upsert_persistent_task_status("stu_1304", "t_1", "Resume Analysis", "running")
    upsert_persistent_task_status("stu_1304", "t_1", "Resume Analysis", "completed", "/reports/r1")

    res = get_persistent_task_status_list("stu_1304")
    assert res["success"] is True
    assert len(res["tasks"]) == 1
    task = res["tasks"][0]
    assert task["status_text"] == "Completed"
    assert task["keyboard_focusable"] is True
    assert task["result_url"] == "/reports/r1"
