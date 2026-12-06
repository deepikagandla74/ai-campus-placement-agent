"""
Tests for read-only deployment check command (Issue #1271).
"""
import os
import sqlite3
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.deployment_preflight_check import run_readonly_deployment_check


def test_readonly_check_passes_with_valid_env_and_db(tmp_path):
    db_file = str(tmp_path / "app.db")
    conn = sqlite3.connect(db_file)
    conn.execute("CREATE TABLE schema_migrations (version TEXT PRIMARY KEY)")
    conn.commit()
    conn.close()

    res = run_readonly_deployment_check(
        env={"FLASK_SECRET_KEY": "example-secret"},
        db_path=db_file,
    )
    assert res["ok"] is True
    assert res["read_only"] is True
    assert res["db_reachable"] is True
    assert res["migrations_ok"] is True


def test_readonly_check_reports_missing_settings(tmp_path):
    res = run_readonly_deployment_check(env={}, db_path=str(tmp_path / "missing.db"))
    assert res["ok"] is False
    assert "FLASK_SECRET_KEY" in res["missing_settings"]
    assert len(res["issues"]) == 2
