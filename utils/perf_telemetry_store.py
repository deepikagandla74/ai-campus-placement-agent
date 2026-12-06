import math
import threading
import tracemalloc
from collections import deque
from datetime import datetime, timezone
from typing import Any, Deque, Dict, List, Optional, Sequence, Tuple


class PerfTelemetryError(Exception):
    """Raised when performance telemetry configuration inputs fail validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def compute_percentile_ms(samples: Sequence[float], percentile: float) -> float:
    """
    Computes the nearest-rank percentile (e.g. 50, 95, 99) in milliseconds from a
    non-empty sequence of latency samples.
    """
    if not samples:
        return 0.0
    ordered = sorted(float(s) for s in samples)
    n = len(ordered)
    rank = max(1, math.ceil((float(percentile) / 100.0) * n))
    idx = min(n - 1, rank - 1)
    return round(ordered[idx], 3)


def ensure_tracemalloc_started() -> bool:
    """
    Starts Python's `tracemalloc` allocator tracer if not already running so
    per-request current and peak heap allocation deltas can be measured.
    """
    if not tracemalloc.is_tracing():
        tracemalloc.start()
        return True
    return False


class RingBufferTelemetryCollector:
    """
    Thread-safe (`threading.RLock`) fixed-capacity ring-buffer metrics collector.

    Maintains bounded `collections.deque(maxlen=window_size)` sliding windows per
    `(method, route_rule)` as well as a global ring buffer, recording:
      - Rolling `p50`, `p95`, and `p99` response latencies (`ms`)
      - Exact HTTP status code and status class (`2xx`, `3xx`, `4xx`, `5xx`) counts
      - Per-request `tracemalloc` net and peak allocation deltas (`bytes` & `KiB`)
    """

    def __init__(
        self,
        window_size: int = 256,
        excluded_prefixes: Sequence[str] = ("/api/perf-telemetry", "/static/"),
    ) -> None:
        if int(window_size) < 5:
            raise PerfTelemetryError("window_size must be at least 5.")

        self._window_size = int(window_size)
        self._excluded_prefixes: Tuple[str, ...] = tuple(excluded_prefixes)
        self._lock = threading.RLock()

        # Global sliding windows
        self._global_latencies_ms: Deque[float] = deque(maxlen=self._window_size)
        self._global_alloc_deltas_bytes: Deque[int] = deque(maxlen=self._window_size)
        self._global_status_counts: Dict[str, int] = {}
        self._global_status_classes: Dict[str, int] = {
            "2xx": 0,
            "3xx": 0,
            "4xx": 0,
            "5xx": 0,
        }
        self._total_requests_recorded = 0

        # Per-route ring buffers keyed by `"<METHOD> <ROUTE>"`
        self._routes: Dict[str, Dict[str, Any]] = {}

    @property
    def window_size(self) -> int:
        return self._window_size

    def is_path_excluded(self, path: str) -> bool:
        clean = (path or "").strip()
        return any(clean.startswith(prefix) for prefix in self._excluded_prefixes)

    def _get_or_create_route_bucket(self, method: str, route: str) -> Dict[str, Any]:
        route_key = f"{method.upper()} {route}"
        bucket = self._routes.get(route_key)
        if bucket is None:
            bucket = {
                "route_key": route_key,
                "method": method.upper(),
                "route": route,
                "total_requests": 0,
                "latencies_ms": deque(maxlen=self._window_size),
                "alloc_delta_bytes": deque(maxlen=self._window_size),
                "peak_alloc_bytes": deque(maxlen=self._window_size),
                "status_counts": {},
                "status_classes": {"2xx": 0, "3xx": 0, "4xx": 0, "5xx": 0},
                "last_seen_utc": "",
            }
            self._routes[route_key] = bucket
        return bucket

    def record_observation(
        self,
        method: str,
        route: str,
        status_code: int,
        latency_ms: float,
        alloc_delta_bytes: int = 0,
        peak_delta_bytes: int = 0,
    ) -> Dict[str, Any]:
        """
        Records a single completed HTTP request observation into the global and
        per-route bounded ring buffers.
        """
        clean_method = (method or "GET").strip().upper()
        clean_route = (route or "/").strip()
        code = int(status_code)
        lat = max(0.0, round(float(latency_ms), 4))
        net_bytes = int(alloc_delta_bytes)
        peak_bytes = max(0, int(peak_delta_bytes))

        status_str = str(code)
        if 200 <= code < 300:
            status_class = "2xx"
        elif 300 <= code < 400:
            status_class = "3xx"
        elif 400 <= code < 500:
            status_class = "4xx"
        else:
            status_class = "5xx"

        now_iso = datetime.now(timezone.utc).isoformat()

        with self._lock:
            self._total_requests_recorded += 1
            self._global_latencies_ms.append(lat)
            self._global_alloc_deltas_bytes.append(net_bytes)
            self._global_status_counts[status_str] = (
                self._global_status_counts.get(status_str, 0) + 1
            )
            self._global_status_classes[status_class] = (
                self._global_status_classes.get(status_class, 0) + 1
            )

            bucket = self._get_or_create_route_bucket(clean_method, clean_route)
            bucket["total_requests"] += 1
            bucket["latencies_ms"].append(lat)
            bucket["alloc_delta_bytes"].append(net_bytes)
            bucket["peak_alloc_bytes"].append(peak_bytes)
            bucket["status_counts"][status_str] = (
                bucket["status_counts"].get(status_str, 0) + 1
            )
            bucket["status_classes"][status_class] = (
                bucket["status_classes"].get(status_class, 0) + 1
            )
            bucket["last_seen_utc"] = now_iso

        return {
            "route_key": f"{clean_method} {clean_route}",
            "status_code": code,
            "latency_ms": lat,
            "alloc_delta_bytes": net_bytes,
            "peak_delta_bytes": peak_bytes,
        }

    def get_snapshot(self) -> Dict[str, Any]:
        """
        Computes rolling `p50`/`p95`/`p99` response times, status-code distributions,
        and `tracemalloc` allocation deltas across all tracked routes.
        """
        with self._lock:
            global_lats = list(self._global_latencies_ms)
            global_allocs = list(self._global_alloc_deltas_bytes)

            route_summaries: List[Dict[str, Any]] = []
            for bucket in self._routes.values():
                lats = list(bucket["latencies_ms"])
                allocs = list(bucket["alloc_delta_bytes"])
                peaks = list(bucket["peak_alloc_bytes"])

                avg_alloc_kib = (
                    round((sum(allocs) / len(allocs)) / 1024.0, 2) if allocs else 0.0
                )
                max_peak_kib = (
                    round(max(peaks) / 1024.0, 2) if peaks else 0.0
                )

                route_summaries.append(
                    {
                        "route_key": bucket["route_key"],
                        "method": bucket["method"],
                        "route": bucket["route"],
                        "total_requests": bucket["total_requests"],
                        "window_samples": len(lats),
                        "p50_ms": compute_percentile_ms(lats, 50),
                        "p95_ms": compute_percentile_ms(lats, 95),
                        "p99_ms": compute_percentile_ms(lats, 99),
                        "max_ms": round(max(lats), 3) if lats else 0.0,
                        "avg_alloc_delta_kib": avg_alloc_kib,
                        "max_peak_alloc_kib": max_peak_kib,
                        "status_counts": dict(sorted(bucket["status_counts"].items())),
                        "status_classes": dict(bucket["status_classes"]),
                        "last_seen_utc": bucket["last_seen_utc"],
                    }
                )

            # Sort hottest / highest-p95 routes first
            route_summaries.sort(key=lambda r: (r["p95_ms"], r["total_requests"]), reverse=True)

            traced_current, traced_peak = (
                tracemalloc.get_traced_memory() if tracemalloc.is_tracing() else (0, 0)
            )

            avg_global_alloc_kib = (
                round((sum(global_allocs) / len(global_allocs)) / 1024.0, 2)
                if global_allocs
                else 0.0
            )

            return {
                "generated_at_utc": datetime.now(timezone.utc).isoformat(),
                "window_size": self._window_size,
                "tracemalloc_active": tracemalloc.is_tracing(),
                "process_traced_current_kib": round(traced_current / 1024.0, 2),
                "process_traced_peak_kib": round(traced_peak / 1024.0, 2),
                "summary": {
                    "total_requests": self._total_requests_recorded,
                    "tracked_routes_count": len(route_summaries),
                    "p50_ms": compute_percentile_ms(global_lats, 50),
                    "p95_ms": compute_percentile_ms(global_lats, 95),
                    "p99_ms": compute_percentile_ms(global_lats, 99),
                    "avg_alloc_delta_kib": avg_global_alloc_kib,
                    "status_counts": dict(sorted(self._global_status_counts.items())),
                    "status_classes": dict(self._global_status_classes),
                },
                "routes": route_summaries,
            }

    def reset(self) -> None:
        with self._lock:
            self._global_latencies_ms.clear()
            self._global_alloc_deltas_bytes.clear()
            self._global_status_counts.clear()
            self._global_status_classes = {"2xx": 0, "3xx": 0, "4xx": 0, "5xx": 0}
            self._total_requests_recorded = 0
            self._routes.clear()


_DEFAULT_TELEMETRY_COLLECTOR = RingBufferTelemetryCollector(window_size=256)


def get_default_telemetry_collector() -> RingBufferTelemetryCollector:
    return _DEFAULT_TELEMETRY_COLLECTOR