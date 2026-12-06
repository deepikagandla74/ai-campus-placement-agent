import tempfile
from pathlib import Path

from flask import Blueprint, jsonify, render_template, request

from utils.sqlite_wal_profiler import (
    SqliteProfilerError,
    create_wal_tuned_connection,
    inspect_sqlite_pragmas,
    run_sqlite_wal_concurrency_benchmark,
)

sqlite_perf_lab_bp = Blueprint("sqlite_perf_lab", __name__)


def _get_reference_wal_pragmas() -> dict:
    with tempfile.TemporaryDirectory() as tmpdir:
        sample_db = Path(tmpdir) / "pragma_check.db"
        conn = create_wal_tuned_connection(sample_db)
        try:
            return inspect_sqlite_pragmas(conn)
        finally:
            conn.close()


@sqlite_perf_lab_bp.route("/sqlite-perf-lab", methods=["GET"])
def sqlite_perf_lab_page():
    pragmas = _get_reference_wal_pragmas()
    return render_template("sqlite_perf_lab.html", pragmas=pragmas)


@sqlite_perf_lab_bp.route("/api/sqlite-perf/pragmas", methods=["GET"])
def api_get_sqlite_wal_pragmas():
    pragmas = _get_reference_wal_pragmas()
    return jsonify({"success": True, "pragmas": pragmas}), 200


@sqlite_perf_lab_bp.route("/api/sqlite-perf/benchmark", methods=["POST"])
def api_run_sqlite_wal_benchmark():
    payload = request.get_json(silent=True) or {}
    try:
        report = run_sqlite_wal_concurrency_benchmark(
            reader_threads=payload.get("reader_threads", 6),
            writer_threads=payload.get("writer_threads", 3),
            ops_per_worker=payload.get("ops_per_worker", 25),
        )
        return jsonify({"success": True, "benchmark": report}), 200
    except SqliteProfilerError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code