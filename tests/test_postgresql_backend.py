"""
Cross-Backend Database Tests: SQLite (Default) & PostgreSQL via DATABASE_URL (#927)
===================================================================================
Validates:
1. Default zero-configuration SQLite works as before when DATABASE_URL is unset.
2. Explicit sqlite:/// and sqlite:///:memory: DATABASE_URL support.
3. Clear, credential-sanitized connection & configuration errors (no silent fallback).
4. DDL & SQL dialect adaptation for PostgreSQL (AUTOINCREMENT, PRAGMA, sqlite_master,
   INSERT OR IGNORE/REPLACE, quote-safe '?' -> '%s', LIKE '%' escaping, lastrowid, RowDict).
5. End-to-end migrations, introspection, CRUD repositories, and HTTP health checks
   running on the active backend (SQLite locally, PostgreSQL in CI when DATABASE_URL is set).
"""

import builtins
import datetime as dt
from decimal import Decimal
import sqlite3
from unittest.mock import MagicMock, patch

import pytest

from db.connection import (
    DatabaseConfigurationError,
    DatabaseConnectionError,
    create_connection,
    get_connection,
    get_database_backend_type,
    get_table_columns,
    is_postgres_connection,
    list_tables,
    table_exists,
    transaction,
)
from db.migrations import (
    MIGRATIONS,
    _migration_025_fts5_notes_questions,
    get_applied_migrations,
    init_db,
    run_migrations,
)
from db.analyses import get_analysis, save_analysis
from db.interviews import create_interview_session, get_interview_session
from db.streaks import get_student_streak, record_preparation_activity
from db.system import verify_database_integrity
from db.tracker import (
    get_job_application_by_id,
    save_job_application,
    update_job_application_status,
)
from db.users import create_user, get_user_by_email, get_user_by_id
from utils.persistent_db import (
    PostgresConnectionWrapper,
    PostgresCursorWrapper,
    RowDict,
    convert_sqlite_to_postgres_ddl,
    parse_database_url,
    translate_sql_for_postgres,
)
from utils.user_timezone_service import ensure_user_timezone_schema


class TestDefaultSQLiteAndUrlParsing:
    """Acceptance criterion: With no setting, SQLite works exactly as before."""

    def test_unset_database_url_uses_sqlite_default(self, tmp_path, monkeypatch):
        monkeypatch.delenv("DATABASE_URL", raising=False)
        monkeypatch.delenv("POSTGRES_URL", raising=False)
        monkeypatch.delenv("POSTGRES_PRISMA_URL", raising=False)

        import config
        db_file = str(tmp_path / "default_sqlite.db")
        monkeypatch.setattr(config, "DATABASE_PATH", db_file)

        assert get_database_backend_type() == "sqlite"
        conn = create_connection()
        try:
            assert isinstance(conn, sqlite3.Connection)
            assert not is_postgres_connection(conn)
            mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
            assert mode.lower() == "wal"
        finally:
            conn.close()

    def test_fts5_migration_skips_postgres_cursor_without_connection_attribute(self):
        cursor = PostgresCursorWrapper(MagicMock())

        assert not hasattr(cursor, "connection")
        _migration_025_fts5_notes_questions(cursor)

    def test_timezone_schema_uses_postgres_compatible_boolean_default(self):
        raw_cursor = MagicMock()
        raw_cursor.description = None
        raw_cursor.fetchall.return_value = []
        cursor = PostgresCursorWrapper(raw_cursor)

        ensure_user_timezone_schema(cursor)

        create_table_sql = raw_cursor.execute.call_args_list[0].args[0]
        assert "auto_detect BOOLEAN NOT NULL DEFAULT TRUE" in create_table_sql

    def test_sqlite_url_in_database_url(self, tmp_path, monkeypatch):
        db_file = tmp_path / "uri_sqlite.db"
        monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file}")

        assert get_database_backend_type() == "sqlite"
        with get_connection() as conn:
            assert isinstance(conn, sqlite3.Connection)
            conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT)")
            conn.execute("INSERT INTO items (name) VALUES (?)", ("sample",))
            conn.commit()
            row = conn.execute("SELECT name FROM items").fetchone()
            assert row["name"] == "sample"

    def test_sqlite_memory_url(self, monkeypatch):
        monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")
        assert get_database_backend_type() == "sqlite"
        with get_connection() as conn:
            assert isinstance(conn, sqlite3.Connection)
            assert conn.execute("SELECT 42").fetchone()[0] == 42


class TestConnectionErrorHandling:
    """Acceptance criterion: Connection errors produce a clear message."""

    def test_unsupported_database_url_scheme_raises_clear_error(self, monkeypatch):
        monkeypatch.setenv("DATABASE_URL", "mysql://admin:topsecret@db.college.edu:3306/campus")
        with pytest.raises(DatabaseConfigurationError) as exc_info:
            create_connection()

        msg = str(exc_info.value)
        assert "Unsupported database URL scheme" in msg
        assert "postgresql://" in msg
        assert "topsecret" not in msg

    def test_malformed_postgres_url_missing_host_raises_clear_error(self, monkeypatch):
        monkeypatch.setenv("DATABASE_URL", "postgresql:///only_db_name")
        with pytest.raises(DatabaseConfigurationError) as exc_info:
            create_connection()

        assert "missing hostname" in str(exc_info.value)

    def test_unreachable_postgres_raises_clear_error_without_secret_leak(self, monkeypatch):
        monkeypatch.setenv(
            "DATABASE_URL",
            "postgresql://campus_user:VerySecretPass99@nonexistent.postgres.invalid:5432/campus_db",
        )
        fake_driver = MagicMock()
        fake_driver.connect.side_effect = RuntimeError("could not translate host name")

        real_import = builtins.__import__

        def _mock_import(name, globals=None, locals=None, fromlist=(), level=0):
            if name == "psycopg":
                raise ImportError("No module named 'psycopg'")
            if name == "psycopg2":
                return fake_driver
            return real_import(name, globals, locals, fromlist, level)

        with patch("builtins.__import__", side_effect=_mock_import):
            with pytest.raises(DatabaseConnectionError) as exc_info:
                create_connection()

        msg = str(exc_info.value)
        assert "Failed to connect to PostgreSQL" in msg
        assert "nonexistent.postgres.invalid:5432/campus_db" in msg
        assert "VerySecretPass99" not in msg

    def test_missing_postgres_driver_raises_clear_error(self, monkeypatch):
        monkeypatch.setenv(
            "DATABASE_URL",
            "postgresql://campus_user:SecretPwd@pg.college.edu:5432/campus_db",
        )
        real_import = builtins.__import__

        def _no_pg_drivers(name, globals=None, locals=None, fromlist=(), level=0):
            if name in ("psycopg", "psycopg2"):
                raise ImportError(f"No module named '{name}'")
            return real_import(name, globals, locals, fromlist, level)

        with patch("builtins.__import__", side_effect=_no_pg_drivers):
            with pytest.raises(DatabaseConnectionError) as exc_info:
                create_connection()

        msg = str(exc_info.value)
        assert "no PostgreSQL driver is installed" in msg
        assert "psycopg2-binary" in msg
        assert "SecretPwd" not in msg

    def test_parse_database_url_masks_credentials(self):
        parsed = parse_database_url("postgresql://alice:MySuperSecret@db.local:5433/prod")
        assert parsed["configured"] is True
        assert parsed["engine"] == "postgres"
        assert parsed["port"] == 5433
        assert "MySuperSecret" not in parsed["sanitized_url"]
        assert "alice:***@" in parsed["sanitized_url"]


class TestPostgresDialectTranslation:
    """Validates SQLite -> PostgreSQL query & DDL adapter rules."""

    def test_ddl_conversion(self):
        sqlite_ddl = """
        PRAGMA foreign_keys = ON;
        CREATE TABLE IF NOT EXISTS sample_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT NOT NULL COLLATE NOCASE UNIQUE,
            payload BLOB,
            note TEXT DEFAULT 'AUTOINCREMENT text literal stays untouched',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );
        """
        pg_ddl = convert_sqlite_to_postgres_ddl(sqlite_ddl)
        assert "PRAGMA" not in pg_ddl
        assert "SERIAL PRIMARY KEY" in pg_ddl
        assert "BYTEA" in pg_ddl
        assert "TIMESTAMP" in pg_ddl
        assert "COLLATE NOCASE" not in pg_ddl
        assert "'AUTOINCREMENT text literal stays untouched'" in pg_ddl

    def test_qmark_translation_respects_literals_and_escapes_percent(self):
        sql = "SELECT * FROM analyses WHERE note != 'Ready?' AND company_name LIKE '%Goog%' AND student_id = ?"
        pg_sql = translate_sql_for_postgres(sql, has_params=True)
        assert "'Ready?'" in pg_sql
        assert "'%%Goog%%'" in pg_sql
        assert pg_sql.endswith("student_id = %s")

    def test_insert_or_ignore_and_replace_translation(self):
        ig = translate_sql_for_postgres(
            "INSERT OR IGNORE INTO cohort_benchmarks (id, tier) VALUES (?, ?)",
            has_params=True,
        )
        assert "INSERT INTO cohort_benchmarks" in ig
        assert "ON CONFLICT DO NOTHING" in ig

        rep = translate_sql_for_postgres(
            "INSERT OR REPLACE INTO interviews (id, analysis_id, completed) VALUES (?, ?, ?)",
            has_params=True,
        )
        assert "INSERT INTO interviews" in rep
        assert "ON CONFLICT (id) DO UPDATE SET" in rep
        assert "analysis_id = excluded.analysis_id" in rep
        assert "completed = excluded.completed" in rep

    def test_sqlite_master_and_pragma_translation(self):
        sm = translate_sql_for_postgres(
            "SELECT name FROM sqlite_master WHERE type='table' AND name = ?",
            has_params=True,
        )
        assert "pg_tables" in sm
        assert "name = %s" in sm

        raw_cur = MagicMock()
        raw_cur.description = [("cid",), ("name",), ("type",), ("notnull",), ("dflt_value",), ("pk",)]
        raw_cur.fetchall.return_value = [(0, "id", "text", 1, None, 0), (1, "email", "text", 1, None, 0)]
        cur = PostgresCursorWrapper(raw_cur)
        cur.execute("PRAGMA table_info(users)")
        executed_sql = raw_cur.execute.call_args[0][0]
        assert "information_schema.columns" in executed_sql
        cols = [r["name"] for r in cur.fetchall()]
        assert cols == ["id", "email"]

    def test_row_dict_normalizes_postgres_types(self):
        raw_cur = MagicMock()
        raw_cur.description = [("created_at",), ("day",), ("total",), ("avg_score",)]
        raw_cur.fetchone.return_value = (
            dt.datetime(2026, 12, 1, 10, 30, 0),
            dt.date(2026, 12, 1),
            Decimal("12"),
            Decimal("84.5"),
        )
        cur = PostgresCursorWrapper(raw_cur)
        row = cur.fetchone()
        assert isinstance(row, RowDict)
        assert row["created_at"] == "2026-12-01 10:30:00"
        assert row["day"] == "2026-12-01"
        assert row["total"] == 12 and isinstance(row["total"], int)
        assert row["avg_score"] == 84.5 and isinstance(row["avg_score"], float)

    def test_postgres_connection_wrapper_executescript_and_rollback(self):
        raw_conn = MagicMock()
        raw_cur = MagicMock()
        raw_conn.cursor.return_value = raw_cur

        with PostgresConnectionWrapper(raw_conn) as pg_conn:
            pg_conn.executescript("CREATE TABLE t (id INTEGER PRIMARY KEY AUTOINCREMENT); INSERT INTO t VALUES (1);")
        raw_conn.commit.assert_called_once()
        raw_conn.close.assert_called_once()
        assert raw_cur.execute.call_count == 2
        assert "SERIAL PRIMARY KEY" in raw_cur.execute.call_args_list[0][0][0]

        raw_conn2 = MagicMock()
        raw_conn2.cursor.return_value = MagicMock()
        with pytest.raises(ValueError):
            with PostgresConnectionWrapper(raw_conn2):
                raise ValueError("fail tx")
        raw_conn2.rollback.assert_called_once()
        raw_conn2.close.assert_called_once()


class TestCrossBackendEndToEnd:
    """
    Runs the same migrations, introspection, repository CRUD, and transaction
    tests against whichever backend is configured: SQLite (default) or PostgreSQL
    (when DATABASE_URL is set, e.g. in CI).
    """

    @pytest.fixture
    def active_db(self, tmp_path, monkeypatch):
        from utils.persistent_db import is_persistent_database_configured
        if is_persistent_database_configured():
            init_db()
            return None
        db_file = str(tmp_path / "cross_backend.db")
        import config
        monkeypatch.setattr(config, "DATABASE_PATH", db_file)
        init_db(db_file)
        return db_file

    def test_migrations_and_introspection_across_backends(self, active_db):
        with get_connection(active_db) as conn:
            cur = conn.cursor()
            applied = get_applied_migrations(cur)
            assert len(applied) == len(MIGRATIONS)
            assert table_exists(cur, "users")
            assert table_exists(cur, "analyses")
            assert table_exists(cur, "job_applications")
            assert "email" in get_table_columns(cur, "users")
            assert "analyses" in list_tables(cur)

        # Idempotent re-run
        assert run_migrations(active_db) == 0

    def test_end_to_end_repository_crud_and_transactions(self, active_db):
        # 1. Users & duplicate email check (IntegrityError adapter)
        assert create_user("pg-user-1", "Asha Rao", "Asha.Rao@Campus.Edu", "hash-1") is True
        assert create_user("pg-user-2", "Dup User", "asha.rao@campus.edu", "hash-2") is False

        fetched = get_user_by_email("ASHA.RAO@CAMPUS.EDU")
        assert fetched is not None
        assert fetched["id"] == "pg-user-1"
        assert get_user_by_id("pg-user-1")["name"] == "Asha Rao"

        # 2. Analyses + upsert + Interviews
        save_analysis(
            "pg-ana-1",
            "resume.pdf",
            "Acme Corp",
            "Backend Developer",
            {"ats_score": 87, "job_match": {"match_percentage": 82}},
            student_id="pg-user-1",
        )
        ana = get_analysis("pg-ana-1")
        assert ana is not None
        assert ana["results"]["ats_score"] == 87

        create_interview_session("pg-int-1", "pg-ana-1", [{"q": "Explain ACID transactions"}])
        session = get_interview_session("pg-int-1")
        assert session is not None
        assert len(session["questions"]) == 1

        # 3. Job tracker upsert & update
        save_job_application(
            "pg-app-1",
            "pg-user-1",
            "Acme Corp",
            "SWE",
            status="Applied",
            application_date="2026-12-01",
        )
        assert update_job_application_status("pg-app-1", "pg-user-1", "Interview") is True
        app_row = get_job_application_by_id("pg-app-1", "pg-user-1")
        assert app_row["status"] == "Interview"

        # 4. Streaks upsert (ON CONFLICT DO NOTHING / DO UPDATE)
        streak = record_preparation_activity("pg-user-1", "coding_practice", activity_date="2026-12-01")
        assert streak["total_active_days"] >= 1
        assert get_student_streak("pg-user-1")["total_active_days"] >= 1

        # 5. Rollback safety
        with pytest.raises(RuntimeError):
            with transaction(active_db) as cur:
                cur.execute(
                    "INSERT INTO users (id, name, email, password_hash) VALUES (?, ?, ?, ?)",
                    ("pg-rollback-u", "Temp", "temp@campus.edu", "pwd"),
                )
                raise RuntimeError("trigger rollback")
        assert get_user_by_id("pg-rollback-u") is None

        # 6. Integrity summary
        integrity = verify_database_integrity(active_db)
        assert integrity["healthy"] is True
