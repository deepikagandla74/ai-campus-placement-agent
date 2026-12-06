"""
Tests for carrying request IDs into background analysis tasks (Issue #1280).
"""
import os
import sys
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.request_id_context import (
    format_background_log,
    get_current_request_id,
    run_with_request_id,
    set_current_request_id,
)


def test_request_id_propagates_to_background_thread_without_pii():
    rid = set_current_request_id("req_1280_trace")
    assert get_current_request_id() == "req_1280_trace"

    def background_job():
        return format_background_log(task_id="task_99", stage="step3", status="running")

    with ThreadPoolExecutor(max_workers=1) as pool:
        log_entry = pool.submit(run_with_request_id, rid, background_job).result()

    assert log_entry["request_id"] == "req_1280_trace"
    assert log_entry["task_id"] == "task_99"
    assert log_entry["stage"] == "step3"
    assert "resume_text" not in log_entry
