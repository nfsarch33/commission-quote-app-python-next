# Operations Runbook (Python FastAPI + Next.js)

> **TL;DR (on-call cheat sheet):**
> 1. **Bad API key (`502` spike):** rotate `VENDOR_API_KEY` in AWS Secrets Manager, then run `aws ecs update-service --force-new-deployment`.
> 2. **Vendor outage (`503 UPSTREAM_CIRCUIT_OPEN`):** do **not** restart healthy tasks — Python's circuit breaker auto-probes every 10 s.
> 3. **Proxy failure (`503` from Next.js):** check the co-located `bff` container's `/healthz` and `/ecs/.../bff` logs.

## 1. Environment configuration

### Next.js frontend (`frontend/`)

| Variable | Required | Default | Notes |
|---|:-:|---|---|
| `BACKEND_BASE_URL` | No | `http://127.0.0.1:8000` | Read at request time by `src/app/api/quotes/route.ts` (never `NEXT_PUBLIC_`). |
| `PORT` | No | `3000` | Standalone server listening port. |

### Python FastAPI BFF (`backend/app/config.py`)

| Variable | Required | Default | Production rule |
|---|:-:|---|---|
| `VENDOR_API_KEY` | Yes* | — | Minimum 16 chars (*or provide `VENDOR_API_KEY_SECRET_ARN` for lazy `boto3` Secrets Manager fetch) |
| `VENDOR_API_KEY_SECRET_ARN` | No | — | Optional AWS Secrets Manager ARN loaded via `app/secrets.py` |
| `VENDOR_BASE_URL` | Yes | — | Must use `https://` when `NODE_ENV=production` unless `ALLOW_INSECURE_VENDOR_URL=true` |
| `NODE_ENV` | No | `development` | `development` \| `test` \| `production` |
| `BFF_PORT` | No | `8000` | `0`–`65535` (`3000` default outside Docker) |
| `ALLOW_INSECURE_VENDOR_URL` | No | `false` | `true` only for internal/local mock vendor |
| `VENDOR_TIMEOUT_MS` | No | `2000` | Per-attempt timeout (`50`–`30000` ms) |
| `VENDOR_MAX_RETRIES` | No | `2` | Retries after attempt 1 (`0`–`5`) |
| `VENDOR_TOTAL_BUDGET_MS` | No | `8000` | Whole-request deadline |
| `BREAKER_FAILURE_THRESHOLD` | No | `5` | Consecutive `timeout`/`unavailable` calls before opening |
| `BREAKER_OPEN_MS` | No | `10000` | Cooldown before half-open probe |
| `LOG_FORMAT` | No | `json` | `json` (local) or `emf` (CloudWatch Embedded Metric Format) |
| `LOG_LEVEL` | No | `info` | `debug` \| `info` \| `warn` \| `error` |
| `SHUTDOWN_TIMEOUT_MS` | No | `10000` | Graceful drain window (ECS `stopTimeout` is `15s`) |

## 2. Health and readiness probes

| Service | Endpoint | Behaviour |
|---|---|---|
| Next.js frontend | `GET /healthz` | Always `200 {"status":"ok"}` (`Cache-Control: no-store`), ALB target health check |
| Python BFF | `GET /healthz` | Always `200 {"status":"ok"}` — never calls vendor |
| Python BFF | `GET /readyz` | `200 {"status":"ready","vendor":"reachable"\|"unreachable"}`; `503` while draining on `SIGTERM` |
| Mock vendor | `GET /healthz` | `200 {"status":"ok"}` behind `api-key` (`401` without key) |

## 3. CloudWatch Logs Insights & EMF metrics

With `LOG_FORMAT=emf`, the Python BFF emits EMF metrics in namespace `CommissionQuoteApp` (`Service=bff`): `RequestCount`, `RequestLatency`, `VendorAttempts`, `VendorFailures`. Route dimension cardinality is bounded to matched route templates so 404 scanners never inflate CloudWatch metric bills.

```sql
-- 1. Trace a single broker reference ID across Next.js and Python BFF
fields @timestamp, service, msg, route, status, durationMs, vendorAttempts, detail
| filter requestId = "REPLACE_WITH_REQUEST_ID"
| sort @timestamp asc
```

```sql
-- 2. Tail latency percentiles (never rely on Average)
filter msg = "http_request"
| stats count() as reqs, pct(durationMs, 50) as p50, pct(durationMs, 95) as p95, pct(durationMs, 99) as p99 by route
```

## 4. Incident triage & secret rotation (4 scenarios)

1. **`502 UPSTREAM_ERROR` spike:** usually vendor `401` (expired API key). Update the secret in AWS Secrets Manager (`aws secretsmanager put-secret-value ...`) and run `aws ecs update-service --force-new-deployment`.
2. **`503 UPSTREAM_CIRCUIT_OPEN`:** vendor suffered 5+ consecutive failures; breaker auto-probes every 10 s. Do not restart healthy tasks.
3. **`503 UPSTREAM_UNAVAILABLE` from Next.js proxy:** Next.js could not reach `BACKEND_BASE_URL`; inspect the co-located `bff` container's `/healthz` and `/ecs/.../bff` logs.
4. **Graceful shutdown:** on `SIGTERM`, uvicorn flips `/readyz` to `503` immediately and drains in-flight requests inside the 15 s `stopTimeout` window.
