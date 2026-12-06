import time
from typing import Optional
from flask import Blueprint, g, jsonify, request

from utils.response_optimizer import (
    ResponseOptimizer,
    get_default_response_optimizer,
)

http_compression_middleware_bp = Blueprint("http_compression_middleware", __name__)


def register_response_optimizer_hooks(
    bp: Blueprint = http_compression_middleware_bp,
    optimizer: Optional[ResponseOptimizer] = None,
) -> ResponseOptimizer:
    """
    Attaches `before_app_request` and `after_app_request` hooks to `bp` so any
    host Flask app registering the Blueprint automatically gains SHA-256 weak ETag
    `304 Not Modified` short-circuiting and `Accept-Encoding: gzip` compression
    for payloads exceeding 512 bytes.
    """
    active_optimizer = optimizer or get_default_response_optimizer()

    @bp.before_app_request
    def _record_request_start_timestamp() -> None:
        g._resp_opt_start_ns = time.perf_counter_ns()

    @bp.after_app_request
    def _apply_etag_and_gzip_compression(response):
        optimized = active_optimizer.optimize_response(request=request, response=response)
        start_ns = getattr(g, "_resp_opt_start_ns", None)
        if start_ns is not None:
            elapsed_ms = (time.perf_counter_ns() - start_ns) / 1_000_000.0
            optimized.headers.setdefault("X-Response-Time-Ms", f"{elapsed_ms:.3f}")
        return optimized

    return active_optimizer


register_response_optimizer_hooks(http_compression_middleware_bp)


@http_compression_middleware_bp.route("/api/perf/compression-stats", methods=["GET"])
def api_get_compression_stats():
    stats = get_default_response_optimizer().get_stats()
    return jsonify({"success": True, "stats": stats}), 200


@http_compression_middleware_bp.route("/api/perf/compression-stats/reset", methods=["POST"])
def api_reset_compression_stats():
    opt = get_default_response_optimizer()
    opt.reset_stats()
    return jsonify({"success": True, "stats": opt.get_stats()}), 200