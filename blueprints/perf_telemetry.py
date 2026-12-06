import json
import time
import tracemalloc
from typing import Optional

from flask import Blueprint, Response, g, jsonify, render_template, request

from utils.perf_telemetry_store import (
    RingBufferTelemetryCollector,
    ensure_tracemalloc_started,
    get_default_telemetry_collector,
)

perf_telemetry_bp = Blueprint("perf_telemetry", __name__)


def register_perf_telemetry_hooks(
    bp: Blueprint = perf_telemetry_bp,
    collector: Optional[RingBufferTelemetryCollector] = None,
) -> RingBufferTelemetryCollector:
    """
    Attaches `before_app_request` and `after_app_request` hooks to capture
    per-route response times, HTTP status distributions, and `tracemalloc`
    memory allocation deltas in the bounded ring-buffer store.
    """
    active_collector = collector or get_default_telemetry_collector()

    @bp.before_app_request
    def _telemetry_before_request() -> None:
        if active_collector.is_path_excluded(request.path or ""):
            return
        ensure_tracemalloc_started()
        curr_bytes, peak_bytes = tracemalloc.get_traced_memory()
        g._perf_tel_start_ns = time.perf_counter_ns()
        g._perf_tel_mem_start = (curr_bytes, peak_bytes)

    @bp.after_app_request
    def _telemetry_after_request(response):
        start_ns = getattr(g, "_perf_tel_start_ns", None)
        if start_ns is None:
            return response

        elapsed_ms = (time.perf_counter_ns() - start_ns) / 1_000_000.0
        mem_start = getattr(g, "_perf_tel_mem_start", (0, 0))
        if tracemalloc.is_tracing():
            curr_after, peak_after = tracemalloc.get_traced_memory()
            alloc_delta = curr_after - int(mem_start[0])
            peak_delta = max(0, peak_after - int(mem_start[0]))
        else:
            alloc_delta = 0
            peak_delta = 0

        route_rule = (
            request.url_rule.rule
            if getattr(request, "url_rule", None) is not None
            else (request.path or "/")
        )
        active_collector.record_observation(
            method=request.method or "GET",
            route=route_rule,
            status_code=response.status_code,
            latency_ms=elapsed_ms,
            alloc_delta_bytes=alloc_delta,
            peak_delta_bytes=peak_delta,
        )
        return response

    return active_collector


register_perf_telemetry_hooks(perf_telemetry_bp)


@perf_telemetry_bp.route("/perf-telemetry", methods=["GET"])
def perf_telemetry_dashboard_page():
    snapshot = get_default_telemetry_collector().get_snapshot()
    return render_template("perf_telemetry.html", snapshot=snapshot)


@perf_telemetry_bp.route("/api/perf-telemetry/metrics", methods=["GET"])
def api_get_perf_telemetry_metrics():
    snapshot = get_default_telemetry_collector().get_snapshot()
    return jsonify({"success": True, "telemetry": snapshot}), 200


@perf_telemetry_bp.route("/api/perf-telemetry/reset", methods=["POST"])
def api_reset_perf_telemetry_metrics():
    collector = get_default_telemetry_collector()
    collector.reset()
    return jsonify({"success": True, "telemetry": collector.get_snapshot()}), 200


@perf_telemetry_bp.route("/api/perf-telemetry/export.json", methods=["GET"])
def api_export_perf_telemetry_json():
    snapshot = get_default_telemetry_collector().get_snapshot()
    body = json.dumps(snapshot, indent=2) + "\n"
    return Response(
        body,
        mimetype="application/json; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="route_perf_telemetry_snapshot.json"'
        },
    )