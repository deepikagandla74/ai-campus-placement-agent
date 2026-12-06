import uuid
from typing import Any, Dict, List

from flask import Blueprint, Response, jsonify, request, session, stream_with_context

from utils.streaming_export_engine import (
    ALLOWED_STREAM_TABLES,
    SUPPORTED_STREAM_FORMATS,
    StreamingExportError,
    build_streaming_response_spec,
    iter_sqlite_table_rows,
    iter_synthetic_placement_rows,
    validate_stream_row_limit,
)

streaming_exports_bp = Blueprint("streaming_exports", __name__)

SYNTHETIC_COLUMNS = (
    "record_id",
    "student_roll",
    "branch",
    "cgpa",
    "company",
    "ctc_lpa",
    "stage",
)


def _resolve_stream_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@streaming_exports_bp.route("/api/streaming-exports/catalog", methods=["GET"])
def api_streaming_exports_catalog():
    return (
        jsonify(
            {
                "success": True,
                "supported_formats": list(SUPPORTED_STREAM_FORMATS),
                "tables": {
                    name: {
                        "label": meta["label"],
                        "columns": list(meta["columns"]),
                    }
                    for name, meta in ALLOWED_STREAM_TABLES.items()
                },
            }
        ),
        200,
    )


@streaming_exports_bp.route("/api/streaming-exports/table/<table_name>", methods=["GET"])
def api_stream_sqlite_table_export(table_name: str):
    """
    Streams rows from an allow-listed SQLite table scoped to the current user
    session in CSV, NDJSON, or Markdown format via `flask.stream_with_context`.
    """
    user_id = _resolve_stream_user_id()
    fmt = request.args.get("format", "csv")
    try:
        title, columns, row_iter = iter_sqlite_table_rows(
            table_name=table_name,
            user_id=user_id,
        )
        chunk_iter, mimetype, filename = build_streaming_response_spec(
            export_format=fmt,
            title=title,
            columns=columns,
            rows=row_iter,
            filename_stem=f"{table_name}_stream",
        )
        return Response(
            stream_with_context(chunk_iter),
            mimetype=mimetype,
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "X-Accel-Buffering": "no",
                "Cache-Control": "no-store",
            },
        )
    except StreamingExportError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@streaming_exports_bp.route("/api/streaming-exports/benchmark", methods=["GET"])
def api_stream_synthetic_benchmark_export():
    """
    Streams up to 100,000 synthetic placement rows incrementally (`csv`, `ndjson`,
    or `markdown`) with constant O(1) memory overhead using `stream_with_context`.
    """
    fmt = request.args.get("format", "ndjson")
    try:
        row_count = validate_stream_row_limit(request.args.get("rows"), default=500)
        chunk_iter, mimetype, filename = build_streaming_response_spec(
            export_format=fmt,
            title=f"Campus Placement Archive Stream ({row_count} Records)",
            columns=SYNTHETIC_COLUMNS,
            rows=iter_synthetic_placement_rows(row_count),
            filename_stem=f"placement_archive_{row_count}_rows",
        )
        return Response(
            stream_with_context(chunk_iter),
            mimetype=mimetype,
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "X-Accel-Buffering": "no",
                "Cache-Control": "no-store",
            },
        )
    except StreamingExportError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@streaming_exports_bp.route("/api/streaming-exports/custom", methods=["POST"])
def api_stream_custom_rows_export():
    """
    Accepts a JSON payload (`format`, `title`, `columns`, `rows`) and streams
    back formatted CSV, NDJSON, or Markdown chunks incrementally.
    """
    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict):
        return jsonify({"success": False, "message": "Invalid JSON payload."}), 400

    fmt = str(payload.get("format") or "csv")
    title = str(payload.get("title") or "Custom Placement Export").strip()
    filename_stem = str(payload.get("filename") or "custom_placement_export").strip()
    raw_rows = payload.get("rows")

    if not isinstance(raw_rows, list):
        return jsonify({"success": False, "message": "'rows' must be a JSON array of objects."}), 400

    raw_cols = payload.get("columns")
    if isinstance(raw_cols, list) and raw_cols:
        columns: List[str] = [str(c).strip() for c in raw_cols if str(c).strip()]
    elif raw_rows and isinstance(raw_rows[0], dict):
        columns = [str(k) for k in raw_rows[0].keys()]
    else:
        columns = ["id", "value"]

    dict_rows: Iterable[Dict[str, Any]] = (
        row if isinstance(row, dict) else {"value": row} for row in raw_rows
    )

    try:
        chunk_iter, mimetype, filename = build_streaming_response_spec(
            export_format=fmt,
            title=title,
            columns=columns,
            rows=dict_rows,
            filename_stem=filename_stem,
        )
        return Response(
            stream_with_context(chunk_iter),
            mimetype=mimetype,
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "X-Accel-Buffering": "no",
                "Cache-Control": "no-store",
            },
        )
    except StreamingExportError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code