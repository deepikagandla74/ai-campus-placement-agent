"""
Tests for report file age & size limits with preview (Issue #1274).
"""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.report_retention_cleanup import preview_or_apply_report_cleanup


def test_preview_lists_candidates_without_deleting_and_respects_in_use(tmp_path):
    old_file = tmp_path / "old_report.pdf"
    old_file.write_bytes(b"A" * 100)
    old_time = time.time() - (40 * 86400)
    os.utime(old_file, (old_time, old_time))

    in_use = tmp_path / "active_report.pdf"
    in_use.write_bytes(b"B" * 100)
    os.utime(in_use, (old_time, old_time))

    preview = preview_or_apply_report_cleanup(
        str(tmp_path),
        max_age_days=30,
        dry_run=True,
        in_use_filenames={"active_report.pdf"},
    )
    assert preview["dry_run"] is True
    assert preview["candidate_count"] == 1
    assert preview["candidates"][0]["name"] == "old_report.pdf"
    assert preview["deleted_count"] == 0
    assert old_file.exists()

    applied = preview_or_apply_report_cleanup(
        str(tmp_path),
        max_age_days=30,
        dry_run=False,
        in_use_filenames={"active_report.pdf"},
    )
    assert applied["deleted_count"] == 1
    assert not old_file.exists()
    assert in_use.exists()
