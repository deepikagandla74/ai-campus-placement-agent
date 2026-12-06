from flask import Blueprint, jsonify, render_template, request

from utils.dataset_cache_manager import (
    DatasetCacheError,
    benchmark_cold_vs_warm_reads,
    get_default_dataset_cache,
)

perf_cache_monitor_bp = Blueprint("perf_cache_monitor", __name__)


@perf_cache_monitor_bp.route("/perf-cache-monitor", methods=["GET"])
def perf_cache_monitor_page():
    cache = get_default_dataset_cache()
    return render_template(
        "perf_cache_monitor.html",
        stats=cache.get_stats(),
    )


@perf_cache_monitor_bp.route("/api/perf-cache/stats", methods=["GET"])
def api_get_perf_cache_stats():
    cache = get_default_dataset_cache()
    return jsonify({"success": True, "stats": cache.get_stats()}), 200


@perf_cache_monitor_bp.route("/api/perf-cache/benchmark", methods=["POST"])
def api_run_perf_cache_benchmark():
    payload = request.get_json(silent=True) or {}
    iterations = payload.get("iterations", 50)
    try:
        report = benchmark_cold_vs_warm_reads(iterations=iterations)
        return jsonify({"success": True, "benchmark": report}), 200
    except DatasetCacheError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@perf_cache_monitor_bp.route("/api/perf-cache/clear", methods=["POST"])
def api_clear_perf_cache():
    cache = get_default_dataset_cache()
    cache.clear()
    cache.reset_telemetry()
    return jsonify({"success": True, "stats": cache.get_stats()}), 200