import importlib
import json
import math
import os
import statistics
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from flask import Flask, jsonify, request


class LoadBenchmarkError(Exception):
    """Raised when load-testing configuration parameters fail validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def compute_nearest_rank_percentile(samples: Sequence[float], percentile: float) -> float:
    if not samples:
        return 0.0
    ordered = sorted(float(s) for s in samples)
    n = len(ordered)
    rank = max(1, math.ceil((float(percentile) / 100.0) * n))
    idx = min(n - 1, rank - 1)
    return round(ordered[idx], 3)


def _build_default_workload_app(isolated_db_path: str) -> Tuple[Flask, List[Dict[str, Any]]]:
    """
    Constructs an isolated Flask application registering any available standalone
    Blueprints in `blueprints/` alongside deterministic fallback GET/POST endpoints
    so the load harness runs out-of-the-box in any environment.
    """
    try:
        from config import Config

        setattr(Config, "DATABASE_PATH", isolated_db_path)
    except Exception:
        pass

    app = Flask(__name__, template_folder="../templates")
    app.config["TESTING"] = True
    app.secret_key = "load-benchmark-isolated-secret"

    # Built-in baseline GET/POST endpoints so benchmarks always have representative routes
    @app.route("/api/bench/ping", methods=["GET"])
    def _bench_ping():
        return jsonify({"success": True, "status": "ok"}), 200

    @app.route("/api/bench/echo-score", methods=["POST"])
    def _bench_echo_score():
        data = request.get_json(silent=True) or {}
        cgpa = float(data.get("cgpa", 8.2))
        return jsonify({"success": True, "eligible": cgpa >= 7.0, "cgpa": cgpa}), 200

    scenarios: List[Dict[str, Any]] = [
        {
            "id": "get_bench_ping",
            "method": "GET",
            "path": "/api/bench/ping",
            "json_body": None,
        },
        {
            "id": "post_bench_echo_score",
            "method": "POST",
            "path": "/api/bench/echo-score",
            "json_body": {"cgpa": 8.6, "branch": "CSE"},
        },
    ]

    optional_blueprints: List[Tuple[str, str, List[Dict[str, Any]]]] = [
        (
            "blueprints.drive_notice",
            "drive_notice_bp",
            [
                {
                    "id": "post_drive_notice_format",
                    "method": "POST",
                    "path": "/api/drive-notice/format",
                    "json_body": {
                        "company_name": "Atlassian",
                        "role_title": "SDE-1",
                        "ctc_or_stipend": "48 LPA",
                        "registration_deadline": "Dec 20, 2026",
                    },
                }
            ],
        ),
        (
            "blueprints.study_planner",
            "study_planner_bp",
            [
                {
                    "id": "post_study_planner_generate",
                    "method": "POST",
                    "path": "/api/study-planner/generate",
                    "json_body": {
                        "weekday_hours_per_day": 2.0,
                        "weekend_hours_per_day": 4.0,
                        "block_minutes": 60,
                    },
                },
                {
                    "id": "get_study_planner_blocks",
                    "method": "GET",
                    "path": "/api/study-planner/blocks",
                    "json_body": None,
                },
            ],
        ),
        (
            "blueprints.perf_cache_monitor",
            "perf_cache_monitor_bp",
            [
                {
                    "id": "get_perf_cache_stats",
                    "method": "GET",
                    "path": "/api/perf-cache/stats",
                    "json_body": None,
                }
            ],
        ),
        (
            "blueprints.sqlite_perf_lab",
            "sqlite_perf_lab_bp",
            [
                {
                    "id": "get_sqlite_perf_pragmas",
                    "method": "GET",
                    "path": "/api/sqlite-perf/pragmas",
                    "json_body": None,
                }
            ],
        ),
    ]

    for mod_name, attr_name, bp_scenarios in optional_blueprints:
        try:
            mod = importlib.import_module(mod_name)
            bp_obj = getattr(mod, attr_name, None)
            if bp_obj is not None:
                app.register_blueprint(bp_obj)
                scenarios.extend(bp_scenarios)
        except Exception:
            continue

    return app, scenarios


def run_concurrent_load_benchmark(
    workers: int = 12,
    requests_per_worker: int = 20,
    max_error_rate_pct: float = 1.0,
    max_p95_ms: float = 250.0,
    app_factory: Optional[Callable[[str], Tuple[Flask, List[Dict[str, Any]]]]] = None,
) -> Dict[str, Any]:
    """
    Executes a multi-threaded `concurrent.futures.ThreadPoolExecutor` stress test
    across key GET and POST routes. Each worker maintains its own isolated Flask
    `test_client()` session cookie jar to simulate independent concurrent users.
    """
    try:
        num_workers = int(workers)
        reqs_per_worker = int(requests_per_worker)
        err_budget_pct = float(max_error_rate_pct)
        p95_budget_ms = float(max_p95_ms)
    except (TypeError, ValueError) as exc:
        raise LoadBenchmarkError(
            "workers, requests_per_worker, max_error_rate_pct, and max_p95_ms must be numeric."
        ) from exc

    if not (1 <= num_workers <= 64):
        raise LoadBenchmarkError("workers must be between 1 and 64.")
    if not (1 <= reqs_per_worker <= 500):
        raise LoadBenchmarkError("requests_per_worker must be between 1 and 500.")
    if not (0.0 <= err_budget_pct <= 100.0):
        raise LoadBenchmarkError("max_error_rate_pct must be between 0.0 and 100.0.")
    if p95_budget_ms <= 0.0:
        raise LoadBenchmarkError("max_p95_ms must be greater than 0.")

    with tempfile.TemporaryDirectory() as tmpdir:
        isolated_db = str(Path(tmpdir) / "load_benchmark_session.db")
        factory = app_factory or _build_default_workload_app
        app, scenarios = factory(isolated_db)

        if not scenarios:
            raise LoadBenchmarkError("Workload factory returned zero HTTP route scenarios.")

        # Enable WAL mode on the temporary benchmark DB if created by stateful Blueprints
        start_barrier = threading.Barrier(num_workers)
        results_lock = threading.Lock()
        all_records: List[Dict[str, Any]] = []

        def _simulate_user_session(worker_idx: int) -> None:
            local_records: List[Dict[str, Any]] = []
            with app.test_client() as client:
                try:
                    start_barrier.wait(timeout=10.0)
                except threading.BrokenBarrierError:
                    return

                for step in range(reqs_per_worker):
                    sc = scenarios[(worker_idx + step) % len(scenarios)]
                    method = str(sc.get("method", "GET")).upper()
                    path = str(sc.get("path", "/"))
                    payload = sc.get("json_body")

                    t0 = time.perf_counter()
                    try:
                        if method == "POST":
                            resp = client.post(path, json=payload if payload is not None else {})
                        elif method == "PATCH":
                            resp = client.patch(path, json=payload if payload is not None else {})
                        elif method == "DELETE":
                            resp = client.delete(path)
                        else:
                            resp = client.get(path)
                        status_code = int(resp.status_code)
                    except Exception:
                        status_code = 500
                    elapsed_ms = (time.perf_counter() - t0) * 1000.0

                    local_records.append(
                        {
                            "scenario_id": sc.get("id", f"{method}_{path}"),
                            "method": method,
                            "path": path,
                            "status_code": status_code,
                            "is_error": status_code >= 400,
                            "latency_ms": elapsed_ms,
                        }
                    )

            with results_lock:
                all_records.extend(local_records)

        t_wall_start = time.perf_counter()
        with ThreadPoolExecutor(max_workers=num_workers) as pool:
            futures = [pool.submit(_simulate_user_session, w) for w in range(num_workers)]
            for fut in futures:
                fut.result()
        wall_seconds = max(1e-6, time.perf_counter() - t_wall_start)

    total_requests = len(all_records)
    error_count = sum(1 for r in all_records if r["is_error"])
    success_count = total_requests - error_count
    error_rate_pct = round((error_count / total_requests) * 100.0, 2) if total_requests else 0.0
    throughput_rps = round(total_requests / wall_seconds, 2)

    all_latencies = [r["latency_ms"] for r in all_records]
    global_p50 = compute_nearest_rank_percentile(all_latencies, 50)
    global_p95 = compute_nearest_rank_percentile(all_latencies, 95)
    global_p99 = compute_nearest_rank_percentile(all_latencies, 99)
    global_avg = round(statistics.mean(all_latencies), 3) if all_latencies else 0.0
    global_max = round(max(all_latencies), 3) if all_latencies else 0.0

    status_distribution: Dict[str, int] = {}
    by_endpoint: Dict[str, Dict[str, Any]] = {}

    for rec in all_records:
        code_key = str(rec["status_code"])
        status_distribution[code_key] = status_distribution.get(code_key, 0) + 1

        ep_key = f"{rec['method']} {rec['path']}"
        bucket = by_endpoint.setdefault(
            ep_key,
            {
                "endpoint": ep_key,
                "method": rec["method"],
                "path": rec["path"],
                "latencies": [],
                "requests": 0,
                "errors": 0,
            },
        )
        bucket["latencies"].append(rec["latency_ms"])
        bucket["requests"] += 1
        if rec["is_error"]:
            bucket["errors"] += 1

    endpoint_summaries: List[Dict[str, Any]] = []
    for ep_key in sorted(by_endpoint.keys()):
        b = by_endpoint[ep_key]
        lats = b["latencies"]
        reqs = b["requests"]
        errs = b["errors"]
        endpoint_summaries.append(
            {
                "endpoint": ep_key,
                "method": b["method"],
                "path": b["path"],
                "requests": reqs,
                "errors": errs,
                "error_rate_pct": round((errs / reqs) * 100.0, 2) if reqs else 0.0,
                "avg_ms": round(statistics.mean(lats), 3) if lats else 0.0,
                "p50_ms": compute_nearest_rank_percentile(lats, 50),
                "p95_ms": compute_nearest_rank_percentile(lats, 95),
                "p99_ms": compute_nearest_rank_percentile(lats, 99),
                "max_ms": round(max(lats), 3) if lats else 0.0,
            }
        )

    slo_violations: List[str] = []
    if error_rate_pct > err_budget_pct:
        slo_violations.append(
            f"Error rate {error_rate_pct}% exceeded SLO budget {err_budget_pct}%."
        )
    if global_p95 > p95_budget_ms:
        slo_violations.append(
            f"Aggregate p95 latency {global_p95} ms exceeded SLO budget {p95_budget_ms} ms."
        )

    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "passed": len(slo_violations) == 0,
        "slo_violations": slo_violations,
        "config": {
            "workers": num_workers,
            "requests_per_worker": reqs_per_worker,
            "max_error_rate_pct": err_budget_pct,
            "max_p95_ms": p95_budget_ms,
        },
        "summary": {
            "total_requests": total_requests,
            "successful_requests": success_count,
            "error_requests": error_count,
            "error_rate_pct": error_rate_pct,
            "wall_time_seconds": round(wall_seconds, 4),
            "throughput_rps": throughput_rps,
            "avg_ms": global_avg,
            "p50_ms": global_p50,
            "p95_ms": global_p95,
            "p99_ms": global_p99,
            "max_ms": global_max,
            "status_distribution": dict(sorted(status_distribution.items())),
        },
        "endpoints": endpoint_summaries,
    }


def render_load_benchmark_markdown(report: Dict[str, Any]) -> str:
    cfg = report["config"]
    s = report["summary"]
    badge = "PASS" if report["passed"] else "FAIL"

    lines: List[str] = [
        f"# Concurrent Multi-Endpoint Load Benchmark Report [{badge}]",
        "",
        f"- **Generated At:** `{report['generated_at_utc']}`",
        f"- **Concurrency Profile:** `{cfg['workers']}` concurrent user workers x `{cfg['requests_per_worker']}` requests/worker (`{s['total_requests']}` total requests)",
        f"- **Throughput:** **{s['throughput_rps']} req/sec** (`{s['wall_time_seconds']}s` wall-clock)",
        f"- **Aggregate Latency:** `p50={s['p50_ms']} ms` | `p95={s['p95_ms']} ms` (budget `<= {cfg['max_p95_ms']} ms`) | `p99={s['p99_ms']} ms` | `max={s['max_ms']} ms`",
        f"- **Error Rate:** **{s['error_rate_pct']}%** (`{s['error_requests']}` / `{s['total_requests']}`, budget `<= {cfg['max_error_rate_pct']}%`)",
        f"- **HTTP Status Distribution:** `{json.dumps(s['status_distribution'])}`",
        "",
    ]

    if report["slo_violations"]:
        lines.append("## SLO Violations")
        lines.append("")
        for v in report["slo_violations"]:
            lines.append(f"- {v}")
        lines.append("")

    lines.extend(
        [
            "## Per-Endpoint Latency & Error-Rate Breakdown",
            "",
            "| Endpoint | Requests | Errors | Error Rate (%) | p50 (ms) | p95 (ms) | p99 (ms) | Max (ms) |",
            "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
        ]
    )

    for ep in report["endpoints"]:
        lines.append(
            f"| `{ep['endpoint']}` | {ep['requests']} | {ep['errors']} | "
            f"{ep['error_rate_pct']}% | {ep['p50_ms']} | **{ep['p95_ms']}** | "
            f"{ep['p99_ms']} | {ep['max_ms']} |"
        )

    lines.append("")
    return "\n".join(lines)