# Performance Budgets, SQLite WAL Tuning & Production Scaling Guide

> **Scope:** Target `p50` / `p95` / `p99` latency budgets across all standalone Flask Blueprint categories, SQLite Write-Ahead Logging (WAL) and pragma tuning parameters, Gunicorn `--workers` / `--threads` sizing formulas, client-side `AbortController` + debounce patterns, and CI regression benchmark commands for the **AI Campus Placement Agent**.

---

## 1. Target p50 / p95 / p99 Latency Budgets by Module Category

All API endpoints are measured end-to-end inside the Flask/Gunicorn worker process (`before_request` to `after_request`) under simulated concurrent campus drive traffic (`50` concurrent virtual users on a 2-vCPU / 4 GB RAM instance):

| Module Category | Representative Endpoints | Target `p50` | Target `p95` | Target `p99` | Hard Timeout Ceiling | Primary Bottleneck & Optimization Lever |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| **Static JSON Catalog & Drill Reads** | `GET /api/aptitude-drill/questions`, `GET /api/concurrency-lab/scenarios`, `GET /api/design-patterns` | `< 3 ms` | `< 8 ms` | `< 15 ms` | `100 ms` | Disk I/O & `json.load()`; mitigate via mtime-aware LRU in-memory dataset caching (`utils/dataset_cache_manager.py`). |
| **Stateless Evaluators & Calculators** | `POST /api/capacity-estimator/calculate`, `POST /api/drive-notice/format`, `POST /api/followup-composer/compose` | `< 5 ms` | `< 12 ms` | `< 25 ms` | `150 ms` | Pure arithmetic & string interpolation; keep allocations `O(1)` and avoid dynamic regex compilation. |
| **Regex Document Scanners & Auditors** | `POST /api/offer-auditor/audit`, `POST /api/github-auditor/audit` | `< 12 ms` | `< 30 ms` | `< 60 ms` | `250 ms` | Catastrophic backtracking on 35KB–40KB payloads; pre-compile regex patterns once at module import and cap input length (`<= 40,000` chars). |
| **Session-Scoped SQLite CRUD & Allocators** | `POST /api/study-planner/generate`, `POST /api/mock-rubric/scorecards`, `PATCH /api/onboarding-roadmap/milestones/<id>` | `< 10 ms` | `< 25 ms` | `< 50 ms` | `250 ms` | SQLite write lock contention; enable `PRAGMA journal_mode=WAL` and `busy_timeout=5000` with composite `(user_id, ...)` indexes. |
| **Ephemeral `:memory:` SQLite Sandboxes** | `POST /api/sql-index-lab/analyze` | `< 18 ms` | `< 45 ms` | `< 90 ms` | `500 ms` | DDL schema creation & 3,000-row fixture seeding; enforce `set_progress_handler` VM instruction limits (`500 ms` hard abort). |
| **Artifact Export Generators (`.md`, `.ics`, `.csv`, `.json`)** | `GET /api/study-planner/export`, `GET /api/mock-rubric/export.md`, `POST /api/drive-notice/export.md` | `< 15 ms` | `< 35 ms` | `< 75 ms` | `500 ms` | Large string concatenation & network payload size; enable `Accept-Encoding: gzip` compression and `ETag` caching. |

---

## 2. SQLite WAL & Pragma Tuning Reference

By default, SQLite uses rollback journaling (`DELETE` mode) with `synchronous=FULL` and a `0 ms` busy timeout, which serializes readers behind writers and surfaces `sqlite3.OperationalError: database is locked` spikes during peak campus placement drives.

### Production SQLite Connection Pragmas

Apply the following pragmas immediately upon opening every persistent SQLite connection (`Config.DATABASE_PATH`):

```python
import sqlite3

def configure_tuned_sqlite_connection(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path, timeout=5.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    conn.execute("PRAGMA cache_size = -16000;")
    conn.execute("PRAGMA temp_store = MEMORY;")
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA mmap_size = 67108864;")
    return conn