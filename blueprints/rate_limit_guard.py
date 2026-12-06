from typing import Dict, Optional, Sequence

from flask import Blueprint, Response, g, jsonify, request, session

from utils.idempotency_rate_guard import (
    IdempotencyRateGuardError,
    IdempotencyResponseCache,
    SlidingWindowRateLimiter,
    compute_request_body_fingerprint,
    get_default_idempotency_cache,
    get_default_rate_limiter,
)

rate_limit_guard_bp = Blueprint("rate_limit_guard", __name__)

IDEMPOTENT_MUTATION_METHODS = ("POST", "PUT", "PATCH", "DELETE")
EXCLUDED_GUARD_PREFIXES: Sequence[str] = (
    "/static/",
    "/api/perf/rate-limit-stats",
)


def _resolve_client_identity() -> str:
    if session.get("user_id"):
        return f"user:{session['user_id']}"
    forwarded_for = (request.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
    remote_ip = forwarded_for or request.remote_addr or "127.0.0.1"
    return f"ip:{remote_ip}"


def register_idempotency_and_rate_limit_hooks(
    bp: Blueprint = rate_limit_guard_bp,
    limiter: Optional[SlidingWindowRateLimiter] = None,
    idempotency_cache: Optional[IdempotencyResponseCache] = None,
) -> tuple[SlidingWindowRateLimiter, IdempotencyResponseCache]:
    """
    Attaches `before_app_request` and `after_app_request` hooks to `bp`:
      1. Enforces sliding-window burst rate limits per client & route, returning
         `HTTP 429 Too Many Requests` with a positive integer `Retry-After` header
         when exceeded.
      2. Evaluates `Idempotency-Key` headers on mutating requests (`POST`, `PUT`,
         `PATCH`, `DELETE`), replaying cached `200`/`201` responses within the
         TTL window with `X-Idempotent-Replay: true`.
    """
    active_limiter = limiter or get_default_rate_limiter()
    active_cache = idempotency_cache or get_default_idempotency_cache()

    @bp.before_app_request
    def _enforce_rate_limit_and_idempotency():
        path = request.path or "/"
        if any(path.startswith(prefix) for prefix in EXCLUDED_GUARD_PREFIXES):
            return None

        client_id = _resolve_client_identity()
        method = (request.method or "GET").upper()

        # 1. Check Idempotency-Key cache before counting duplicate retries as burst abuse
        raw_idem_key = request.headers.get("Idempotency-Key")
        if raw_idem_key is not None and method in IDEMPOTENT_MUTATION_METHODS:
            raw_body = request.get_data(cache=True) or b""
            fingerprint = compute_request_body_fingerprint(raw_body)
            try:
                lookup = active_cache.lookup_or_acquire(
                    client_scope=client_id,
                    method=method,
                    path=path,
                    raw_idempotency_key=raw_idem_key,
                    body_fingerprint=fingerprint,
                )
            except IdempotencyRateGuardError as exc:
                return jsonify({"success": False, "message": exc.message}), exc.status_code

            state = lookup["state"]
            if state == "HIT":
                replay_resp = Response(
                    lookup["body"],
                    status=int(lookup["status_code"]),
                    mimetype=lookup["content_type"],
                )
                for h_key, h_val in lookup.get("headers", {}).items():
                    replay_resp.headers[h_key] = h_val
                replay_resp.headers["X-Idempotent-Replay"] = "true"
                replay_resp.headers["Idempotency-Key"] = lookup["idempotency_key"]
                return replay_resp

            if state in ("CONFLICT", "IN_FLIGHT"):
                return (
                    jsonify({"success": False, "message": lookup["message"]}),
                    409,
                )

            g._idem_acquire_context = {
                "composite_key": lookup["composite_key"],
                "idempotency_key": lookup["idempotency_key"],
                "body_fingerprint": lookup["body_fingerprint"],
            }

        # 2. Enforce sliding-window burst rate limit
        bucket_key = f"{client_id}:{method}:{path}"
        decision = active_limiter.evaluate(bucket_key)
        g._rate_limit_decision = decision

        if not decision["allowed"]:
            idem_ctx = getattr(g, "_idem_acquire_context", None)
            if idem_ctx is not None:
                active_cache.release_in_flight(idem_ctx["composite_key"])
                g._idem_acquire_context = None

            retry_after = int(decision["retry_after_seconds"])
            err_resp = jsonify(
                {
                    "success": False,
                    "message": (
                        f"Rate limit exceeded ({decision['limit']} requests per "
                        f"{decision['window_seconds']}s). Retry after {retry_after}s."
                    ),
                    "retry_after_seconds": retry_after,
                }
            )
            err_resp.status_code = 429
            err_resp.headers["Retry-After"] = str(retry_after)
            err_resp.headers["X-RateLimit-Limit"] = str(decision["limit"])
            err_resp.headers["X-RateLimit-Remaining"] = "0"
            return err_resp

        return None

    @bp.after_app_request
    def _store_idempotent_response_and_attach_headers(response: Response) -> Response:
        decision = getattr(g, "_rate_limit_decision", None)
        if decision and decision.get("allowed"):
            response.headers["X-RateLimit-Limit"] = str(decision["limit"])
            response.headers["X-RateLimit-Remaining"] = str(decision["remaining"])
            response.headers["X-RateLimit-Reset"] = str(decision.get("reset_after_seconds", 1))

        idem_ctx = getattr(g, "_idem_acquire_context", None)
        if idem_ctx is not None:
            preserved_headers: Dict[str, str] = {}
            if "Location" in response.headers:
                preserved_headers["Location"] = response.headers["Location"]

            stored = active_cache.store_response(
                composite_key=idem_ctx["composite_key"],
                body_fingerprint=idem_ctx["body_fingerprint"],
                status_code=response.status_code,
                body=response.get_data() if not response.direct_passthrough else b"",
                content_type=response.content_type or "application/json; charset=utf-8",
                headers=preserved_headers,
            )
            if stored:
                response.headers["Idempotency-Key"] = idem_ctx["idempotency_key"]
                response.headers["X-Idempotent-Replay"] = "false"

        return response

    return active_limiter, active_cache


register_idempotency_and_rate_limit_hooks(rate_limit_guard_bp)


@rate_limit_guard_bp.route("/api/perf/rate-limit-stats", methods=["GET"])
def api_get_rate_limit_and_idempotency_stats():
    return (
        jsonify(
            {
                "success": True,
                "rate_limiter": get_default_rate_limiter().get_stats(),
                "idempotency_cache": get_default_idempotency_cache().get_stats(),
            }
        ),
        200,
    )


@rate_limit_guard_bp.route("/api/perf/rate-limit-stats/reset", methods=["POST"])
def api_reset_rate_limit_and_idempotency_stats():
    limiter = get_default_rate_limiter()
    cache = get_default_idempotency_cache()
    limiter.reset()
    cache.reset()
    return (
        jsonify(
            {
                "success": True,
                "rate_limiter": limiter.get_stats(),
                "idempotency_cache": cache.get_stats(),
            }
        ),
        200,
    )