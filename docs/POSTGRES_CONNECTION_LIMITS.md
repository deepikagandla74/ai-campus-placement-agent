# Safe PostgreSQL Connection Limits Guide

When deploying with PostgreSQL (`DATABASE_URL`), each application worker or serverless instance opens its own database connection pool. Exceeding your database server's `max_connections` causes connection failures under load (#1277).

## 1. Sizing Formula

Use the following formula to choose a safe per-worker pool size:

$$\text{max\_pool\_per\_worker} = \left\lfloor \frac{\text{db\_max\_connections} - \text{reserved\_admin\_connections}}{\text{total\_workers}} \right\rfloor$$

- **`reserved_admin_connections`**: Reserve at least `5–10` connections for migrations, backups, and emergency admin access.
- **`total_workers`**: Number of Gunicorn/Uvicorn workers × number of replicas (or peak concurrent serverless instances).

## 2. Recommended Defaults

| Deployment Size | DB `max_connections` | Workers / Instances | Recommended Pool / Worker |
|---|---|---|---|
| Small / Hobby (Vercel + Neon/Supabase) | 20–25 | Up to 10 | `1`–`2` (or use PgBouncer transaction pooling) |
| Medium (4 Gunicorn workers) | 100 | 4 | `15` |
| High-traffic (3 replicas × 4 workers) | 100 | 12 | `5`–`7` |

## 3. Best Practices

- **Use connection pooling (PgBouncer / Neon Pooler)** in serverless deployments where instance counts spike.
- **Keep connections short-lived** and always close connections in `finally` blocks.
- **Monitor active connections** via `SELECT count(*) FROM pg_stat_activity;` during load tests.
