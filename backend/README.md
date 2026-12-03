# Commission Quote App Backend

Python 3.12 async FastAPI Backend-for-Frontend (BFF) and mock vendor service for the Commission Quote App. Ships two services in one package:

- **BFF (`bff`)**: serves `POST /api/quotes`, `GET /healthz`, and `GET /readyz`, validates requests against `contracts/openapi.yaml` (Pydantic v2), manages correlation headers, security headers, structured JSON/EMF logging, retries, and circuit breaking.
- **Mock vendor (`vendor`)**: stands in for the third-party pricing API on `POST /v1/commission-quotes` and `GET /healthz`, with constant-time `api-key` auth, bounded IETF draft-09 idempotency, simulated latency/failures, and integer-cents half-up pricing.

## Setup

Dependencies are managed with `uv` and pinned in `uv.lock`. `boto3` is an optional extra (`aws`) loaded lazily only when `VENDOR_API_KEY_SECRET_ARN` is configured.

```bash
cd backend
uv sync --frozen            # default dev + runtime install (no AWS dependency)
uv sync --frozen --extra aws # include boto3 for AWS Secrets Manager support
```

## Running locally

Start the mock vendor in one terminal:

```bash
VENDOR_API_KEY=dev-vendor-secret-key-16 \
  uv run python -m app.main vendor
```

Start the BFF in a second terminal:

```bash
VENDOR_BASE_URL=http://127.0.0.1:4000 \
VENDOR_API_KEY=dev-vendor-secret-key-16 \
  uv run python -m app.main bff
```

## Testing and quality gates

```bash
cd backend
uv run pytest                        # 172 unit, contract + e2e tests with 95% branch coverage gate
uv run ruff check .                  # lint
uv run ruff format --check .         # formatting
uv run mypy app                      # strict static type check
uv run pip-audit                     # dependency vulnerability audit
```

## Configuration

### BFF environment variables

| Variable | Default | Notes |
|---|---|---|
| `NODE_ENV` | `development` | In `production`, `http://` vendor URLs fail startup unless `ALLOW_INSECURE_VENDOR_URL=true` |
| `BFF_PORT` | `3000` | HTTP listen port (`8000` in Docker / compose) |
| `VENDOR_BASE_URL` | required | Base URL of the vendor API (`http://` or `https://`) |
| `VENDOR_API_KEY` | required* | Vendor API key, 16+ characters (*or set `VENDOR_API_KEY_SECRET_ARN`) |
| `VENDOR_API_KEY_SECRET_ARN` | unset | AWS Secrets Manager ARN (requires the `aws` extra) |
| `AWS_REGION` | unset | Optional AWS region for Secrets Manager |
| `ALLOW_INSECURE_VENDOR_URL` | `false` | Permit `http://` vendor URL when `NODE_ENV=production` |
| `VENDOR_TIMEOUT_MS` | `2000` | Per-attempt upstream timeout (ms) |
| `VENDOR_MAX_RETRIES` | `2` | Retries after initial attempt (`0` to `5`) |
| `VENDOR_TOTAL_BUDGET_MS` | `8000` | Whole-call budget across attempts and backoff (ms) |
| `BREAKER_FAILURE_THRESHOLD` | `5` | Consecutive upstream failures to open circuit |
| `BREAKER_OPEN_MS` | `10000` | Open circuit window before admitting a single probe (ms) |
| `LOG_LEVEL` | `info` | `debug`, `info`, `warning`, or `error` |
| `LOG_FORMAT` | `json` | `json` or `emf` (CloudWatch Embedded Metric Format) |
| `SHUTDOWN_TIMEOUT_MS` | `10000` | Graceful drain timeout on SIGTERM/SIGINT (ms) |

### Mock vendor environment variables

| Variable | Default | Notes |
|---|---|---|
| `VENDOR_PORT` | `4000` | HTTP listen port (`8001` in Docker / compose) |
| `VENDOR_API_KEY` | required | Expected `api-key` header, 8+ characters |
| `FAILURE_RATE` | `0.2` | Share of calls returning simulated 500 or 503 (`0.0` to `1.0`) |
| `SLOW_RATE` | `0.05` | Share of calls delayed by 3 seconds (`0.0` to `1.0`) |
| `IDEMPOTENCY_MAX_ENTRIES` | `10000` | Maximum stored idempotency replays (oldest evicted) |
| `LOG_LEVEL` | `info` | `debug`, `info`, `warning`, or `error` |
| `SHUTDOWN_TIMEOUT_MS` | `10000` | Graceful drain timeout (ms) |

## Container image

The multi-stage `Dockerfile` installs from `uv.lock` with `uv sync --frozen --no-dev --extra aws`, runs as a non-root user on port `8000`, defines a `HEALTHCHECK` on `/healthz`, and defaults to `python -m app.main bff`. Override the command to `["python", "-m", "app.main", "vendor"]` to run the mock vendor from the same image.
