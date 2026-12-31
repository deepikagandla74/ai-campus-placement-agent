"""
Automated Test Suite for Deployment Readiness & Serverless Configuration (#346).
Verifies:
- vercel.json routing and configuration syntax
- api/index.py WSGI entrypoint export
- App initialization and error-free execution in simulated Vercel serverless mode (VERCEL=1)
- Public route availability (/, /healthz, /login, /register, /privacy, /forgot-password, /api/company/Google)
- Full pass of deployment check utility
"""

import os
import json
import ast
import pytest
from pathlib import Path
from utils.deployment_check import (
    check_configuration_files,
    check_app_import_and_init,
    check_public_routes,
    run_deployment_check,
)


def test_vercel_configuration_files_exist():
    """Verify vercel.json and api/index.py exist and are structurally valid."""
    passed, issues = check_configuration_files()
    assert passed is True, f"Configuration file issues: {issues}"

    base_dir = Path(__file__).resolve().parent.parent
    vercel_json = base_dir / "vercel.json"
    with open(vercel_json, "r", encoding="utf-8") as f:
        data = json.load(f)
        assert "builds" in data
        assert any(
            build.get("src") == "api/index.py"
            and build.get("use") == "@vercel/python"
            for build in data["builds"]
        )
        assert "routes" in data
        routes = data["routes"]
        assert any(
            route.get("src") == "/(.*)" and route.get("dest") == "api/index.py"
            for route in routes
        )
        assert any(route.get("handle") == "filesystem" for route in routes)
        assert "rewrites" not in data


def test_api_index_entrypoint():
    """Verify that api.index exports a valid WSGI Flask application callable."""
    entrypoint = Path(__file__).resolve().parent.parent / "api" / "index.py"
    module = ast.parse(entrypoint.read_text(encoding="utf-8"))
    assert any(
        isinstance(statement, ast.Assign)
        and any(
            isinstance(target, ast.Name) and target.id == "app"
            for target in statement.targets
        )
        for statement in module.body
    )

    from api.index import app as vercel_app
    from flask import Flask
    assert isinstance(vercel_app, Flask)
    assert vercel_app.name == "app"


def test_simulated_vercel_environment_app_init():
    """Verify that importing app in simulated Vercel mode creates directories safely."""
    passed, app_instance, errors = check_app_import_and_init(simulated_vercel=True)
    assert passed is True, f"App init errors: {errors}"
    assert app_instance is not None


def test_fresh_database_initializes_schema_for_homepage(monkeypatch, tmp_path):
    """Verify app startup creates the schema needed by the landing page."""
    import config
    from routes import create_app
    from db.migrations import MIGRATIONS, run_migrations

    monkeypatch.setattr(config, "DATABASE_PATH", tmp_path / "fresh.db")
    app = create_app({"TESTING": True})

    response = app.test_client().get("/")

    assert response.status_code == 200
    migration_versions = [migration.version for migration in MIGRATIONS]
    assert len(migration_versions) == len(set(migration_versions))
    assert run_migrations(str(config.DATABASE_PATH)) == 0

    import sqlite3

    with sqlite3.connect(config.DATABASE_PATH) as connection:
        profile_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(student_profiles)")
        }
        saved_question_columns = {
            row[1]
            for row in connection.execute(
                "PRAGMA table_info(bookmarked_interview_questions)"
            )
        }
        assert "backlogs" in profile_columns
        assert {"last_score", "good_score_count"} <= saved_question_columns
        for table in (
            "account_lockouts",
            "failed_login_attempts",
            "faculty_interventions",
            "feature_flags",
        ):
            assert connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
                (table,),
            ).fetchone()


def test_public_routes_respond_with_200():
    """Verify all critical public routes respond with HTTP 200 and expected content."""
    from app import app
    passed, results = check_public_routes(app)
    failed = [r for r in results if not r["passed"]]
    assert passed is True, f"Failed routes: {failed}"


def test_deployment_check_runner_returns_zero():
    """Verify the command-line deployment check returns exit code 0."""
    exit_code = run_deployment_check()
    assert exit_code == 0
