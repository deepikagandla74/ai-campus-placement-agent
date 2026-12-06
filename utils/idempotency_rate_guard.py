import hashlib
import math
import threading
import time
from collections import OrderedDict, deque
from typing import Any, Deque, Dict, Optional, Sequence, Tuple


class IdempotencyRateGuardError(Exception):
    """Raised when rate-limiter or idempotency cache parameters are invalid."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def compute_request_body_fingerprint(raw_body: bytes) -> str:
    """Computes a deterministic SHA-256 digest of a raw HTTP request body."""
    return hashlib.sha256(raw_body or b"").hexdigest()


class SlidingWindowRateLimiter:
    """
    Thread-safe (`threading.RLock`) sliding-window log rate limiter using
    `time.monotonic()` timestamps.

    Tracks per-key request timestamps within `[now - window_seconds, now]` and
    computes an exact positive integer `Retry-After` header whenever burst
    traffic exceeds `max_requests`.
    """

    def __init__(
        self,
        max_requests: int = 60,
        window_seconds: float = 60.0,
        max_tracked_keys: int = 4096,
    ) -> None:
        if int(max_requests) < 1:
            raise IdempotencyRateGuardError("max_requests must be at least 1.")
        if float(window_seconds) <= 0.0:
            raise IdempotencyRateGuardError("window_seconds must be positive.")
        if int(max_tracked_keys) < 16:
            raise IdempotencyRateGuardError("max_tracked_keys must be at least 16.")

        self._max_requests = int(max_requests)
        self._window_seconds = float(window_seconds)
        self._max_tracked_keys = int(max_tracked_keys)
        self._lock = threading.RLock()

        # Maps `client_key` -> `deque[float]` of monotonic timestamps
        self._buckets: OrderedDict[str, Deque[float]] = OrderedDict()
        self._allowed_count = 0
        self._blocked_429_count = 0

    @property
    def max_requests(self) -> int:
        return self._max_requests

    @property
    def window_seconds(self) -> float:
        return self._window_seconds

    def evaluate(
        self,
        client_key: str,
        now_monotonic: Optional[float] = None,
    ) -> Dict[str, Any]:
        """
        Evaluates whether `client_key` may proceed under the sliding window.
        Returns decision metadata including `allowed`, `remaining`, `reset_after_seconds`,
        and positive integer `retry_after_seconds` when blocked.
        """
        key = (client_key or "anonymous").strip() or "anonymous"
        now = float(now_monotonic) if now_monotonic is not None else time.monotonic()
        cutoff = now - self._window_seconds

        with self._lock:
            dq = self._buckets.get(key)
            if dq is None:
                while len(self._buckets) >= self._max_tracked_keys:
                    self._buckets.popitem(last=False)
                dq = deque()
                self._buckets[key] = dq
            else:
                self._buckets.move_to_end(key, last=True)

            # Evict expired timestamps outside the active sliding window
            while dq and dq[0] <= cutoff:
                dq.popleft()

            current_in_window = len(dq)
            if current_in_window >= self._max_requests:
                oldest_ts = dq[0]
                wait_seconds = max(0.001, (oldest_ts + self._window_seconds) - now)
                retry_after = max(1, int(math.ceil(wait_seconds)))
                self._blocked_429_count += 1
                return {
                    "allowed": False,
                    "limit": self._max_requests,
                    "remaining": 0,
                    "window_seconds": int(math.ceil(self._window_seconds)),
                    "retry_after_seconds": retry_after,
                }

            dq.append(now)
            remaining = max(0, self._max_requests - len(dq))
            reset_after = max(
                1,
                int(math.ceil((dq[0] + self._window_seconds) - now)),
            )
            self._allowed_count += 1
            return {
                "allowed": True,
                "limit": self._max_requests,
                "remaining": remaining,
                "window_seconds": int(math.ceil(self._window_seconds)),
                "retry_after_seconds": 0,
                "reset_after_seconds": reset_after,
            }

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()
            self._allowed_count = 0
            self._blocked_429_count = 0

    def get_stats(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "max_requests": self._max_requests,
                "window_seconds": self._window_seconds,
                "active_client_buckets": len(self._buckets),
                "allowed_requests": self._allowed_count,
                "blocked_429_requests": self._blocked_429_count,
            }


class IdempotencyResponseCache:
    """
    Thread-safe (`threading.RLock`) bounded TTL cache storing completed `200`/`201`
    HTTP responses keyed by `(client_scope, method, path, idempotency_key)`.

    Prevents duplicate database mutations under campus Wi-Fi retries or double-clicks:
      - Replays the cached `200`/`201` status, headers, and body when the same
        `Idempotency-Key` and identical payload arrive within `ttl_seconds`.
      - Rejects key reuse with a different request payload (`HTTP 409 Conflict`).
      - Tracks in-flight keys to prevent concurrent duplicate execution.
    """

    def __init__(
        self,
        ttl_seconds: float = 300.0,
        max_entries: int = 2048,
        max_key_length: int = 128,
    ) -> None:
        if float(ttl_seconds) <= 0.0:
            raise IdempotencyRateGuardError("ttl_seconds must be positive.")
        if int(max_entries) < 16:
            raise IdempotencyRateGuardError("max_entries must be at least 16.")

        self._ttl_seconds = float(ttl_seconds)
        self._max_entries = int(max_entries)
        self._max_key_length = int(max_key_length)
        self._lock = threading.RLock()

        # Maps `(client_scope, method, path, idempotency_key)` -> entry dict
        self._entries: OrderedDict[Tuple[str, str, str, str], Dict[str, Any]] = OrderedDict()
        self._in_flight: Dict[Tuple[str, str, str, str], str] = {}

        # Telemetry counters
        self._replays_served = 0
        self._entries_stored = 0
        self._payload_conflicts = 0
        self._expired_purged = 0

    @property
    def ttl_seconds(self) -> float:
        return self._ttl_seconds

    def _purge_expired_locked(self, now: float) -> None:
        expired_keys = [
            k for k, v in self._entries.items() if float(v["expires_at"]) <= now
        ]
        for k in expired_keys:
            del self._entries[k]
            self._expired_purged += 1

    def normalize_key(self, raw_key: Optional[str]) -> str:
        key = (raw_key or "").strip()
        if not key:
            raise IdempotencyRateGuardError("Idempotency-Key header cannot be blank.")
        if len(key) > self._max_key_length:
            raise IdempotencyRateGuardError(
                f"Idempotency-Key exceeds maximum length of {self._max_key_length} characters."
            )
        return key

    def lookup_or_acquire(
        self,
        client_scope: str,
        method: str,
        path: str,
        raw_idempotency_key: str,
        body_fingerprint: str,
        now_monotonic: Optional[float] = None,
    ) -> Dict[str, Any]:
        """
        Checks whether `(client_scope, method, path, key)` already has a valid
        cached response within `ttl_seconds`:
          - `state == "HIT"`: returns cached status, body, content_type, headers
          - `state == "CONFLICT"`: same key reused with a different request body
          - `state == "IN_FLIGHT"`: concurrent duplicate request still executing
          - `state == "MISS"`: caller acquired slot and should execute & call `store_response`
        """
        clean_key = self.normalize_key(raw_idempotency_key)
        composite_key = (
            (client_scope or "anonymous").strip(),
            (method or "POST").strip().upper(),
            (path or "/").strip(),
            clean_key,
        )
        now = float(now_monotonic) if now_monotonic is not None else time.monotonic()

        with self._lock:
            self._purge_expired_locked(now)

            cached = self._entries.get(composite_key)
            if cached is not None:
                if cached["body_fingerprint"] != body_fingerprint:
                    self._payload_conflicts += 1
                    return {
                        "state": "CONFLICT",
                        "message": (
                            "Idempotency-Key was already used with a different request payload."
                        ),
                    }

                self._entries.move_to_end(composite_key, last=True)
                self._replays_served += 1
                remaining_ttl = max(1, int(math.ceil(cached["expires_at"] - now)))
                return {
                    "state": "HIT",
                    "idempotency_key": clean_key,
                    "status_code": cached["status_code"],
                    "body": cached["body"],
                    "content_type": cached["content_type"],
                    "headers": dict(cached["headers"]),
                    "remaining_ttl_seconds": remaining_ttl,
                }

            in_flight_fp = self._in_flight.get(composite_key)
            if in_flight_fp is not None:
                if in_flight_fp != body_fingerprint:
                    self._payload_conflicts += 1
                    return {
                        "state": "CONFLICT",
                        "message": (
                            "Idempotency-Key is currently in-flight with a different request payload."
                        ),
                    }
                return {
                    "state": "IN_FLIGHT",
                    "message": "An identical request with this Idempotency-Key is currently in progress.",
                }

            self._in_flight[composite_key] = body_fingerprint
            return {
                "state": "MISS",
                "composite_key": composite_key,
                "idempotency_key": clean_key,
                "body_fingerprint": body_fingerprint,
            }

    def store_response(
        self,
        composite_key: Tuple[str, str, str, str],
        body_fingerprint: str,
        status_code: int,
        body: bytes,
        content_type: str,
        headers: Optional[Dict[str, str]] = None,
        now_monotonic: Optional[float] = None,
    ) -> bool:
        """
        Stores a completed `200` or `201` response in the TTL cache and releases
        the in-flight lock. Non-200/201 responses release the lock without caching
        so transient 4xx/5xx errors remain retryable.
        """
        now = float(now_monotonic) if now_monotonic is not None else time.monotonic()
        code = int(status_code)

        with self._lock:
            self._in_flight.pop(composite_key, None)

            if code not in (200, 201):
                return False

            self._purge_expired_locked(now)
            while len(self._entries) >= self._max_entries:
                self._entries.popitem(last=False)

            self._entries[composite_key] = {
                "body_fingerprint": body_fingerprint,
                "status_code": code,
                "body": bytes(body),
                "content_type": str(content_type or "application/json; charset=utf-8"),
                "headers": dict(headers or {}),
                "expires_at": now + self._ttl_seconds,
            }
            self._entries_stored += 1
            return True

    def release_in_flight(self, composite_key: Tuple[str, str, str, str]) -> None:
        with self._lock:
            self._in_flight.pop(composite_key, None)

    def reset(self) -> None:
        with self._lock:
            self._entries.clear()
            self._in_flight.clear()
            self._replays_served = 0
            self._entries_stored = 0
            self._payload_conflicts = 0
            self._expired_purged = 0

    def get_stats(self) -> Dict[str, Any]:
        now = time.monotonic()
        with self._lock:
            self._purge_expired_locked(now)
            return {
                "ttl_seconds": self._ttl_seconds,
                "max_entries": self._max_entries,
                "active_cached_responses": len(self._entries),
                "in_flight_keys": len(self._in_flight),
                "entries_stored": self._entries_stored,
                "replays_served": self._replays_served,
                "payload_conflicts": self._payload_conflicts,
                "expired_purged": self._expired_purged,
            }


_DEFAULT_RATE_LIMITER = SlidingWindowRateLimiter(max_requests=60, window_seconds=60.0)
_DEFAULT_IDEMPOTENCY_CACHE = IdempotencyResponseCache(ttl_seconds=300.0, max_entries=2048)


def get_default_rate_limiter() -> SlidingWindowRateLimiter:
    return _DEFAULT_RATE_LIMITER


def get_default_idempotency_cache() -> IdempotencyResponseCache:
    return _DEFAULT_IDEMPOTENCY_CACHE