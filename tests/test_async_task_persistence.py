"""
Tests for persistent asynchronous analysis task state (Issue #1040).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.async_task_store import DurableTaskStore


def test_task_state_persists_across_instances(tmp_path):
    """Two separate DurableTaskStore instances must share persisted task state."""
    db_file = str(tmp_path / "tasks.db")
    store_a = DurableTaskStore(db_path=db_file)
    store_b = DurableTaskStore(db_path=db_file)

    store_a.save_task({
        "task_id": "task_1040_abc",
        "student_id": "stu_1",
        "company_name": "Google",
        "resume_filename": "resume.pdf",
        "status": "in_progress",
        "progress": 50,
        "current_step": "step3",
        "current_step_name": "Matching job description",
        "completed_steps": ["step1", "step2"],
        "completed_sections": {"summary": {"score": 82}},
        "milestones": [{"step": "step1", "status": "done"}],
    })

    loaded = store_b.get_task("task_1040_abc")
    assert loaded is not None
    assert loaded["status"] == "in_progress"
    assert loaded["progress"] == 50
    assert loaded["completed_steps"] == ["step1", "step2"]
    assert loaded["completed_sections"]["summary"]["score"] == 82
