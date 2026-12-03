# Commission Quote App (Python FastAPI + Next.js)

Generates loan commission quotes from a **Next.js (React 19 + TypeScript)** web app through a **Python 3.12 (FastAPI + Pydantic v2 + httpx)** Backend-for-Frontend (BFF) to a simulated third-party vendor API, keeping the vendor API key strictly on the backend.

## Quick start (Docker / Podman — 3 commands)

```bash
cp .env.example .env
docker compose up --build
```

Open [http://localhost:3000](http://localhost:3000). Enter a loan amount (`1,000`–`10,000,000`), loan term (`1`–`360` months), and risk band (`LOW`, `MEDIUM`, `HIGH`), then click **Generate Quote**.

### Local dev without containers (3 terminals)

```bash
# Terminal 1 — Mock vendor (:8001)
cd backend && uv sync --frozen
VENDOR_PORT=8001 VENDOR_API_KEY=change-me-to-a-long-random-string uv run python -m app.main vendor

# Terminal 2 — Python FastAPI BFF (:8000)
cd backend
BFF_PORT=8000 VENDOR_BASE_URL=http://127.0.0.1:8001 VENDOR_API_KEY=change-me-to-a-long-random-string uv run python -m app.main bff

# Terminal 3 — Next.js frontend (:3000)
cd frontend && npm ci && BACKEND_BASE_URL=http://127.0.0.1:8000 npm run dev
```

### Verify everything

```bash
# Backend (ruff + mypy strict + 172 pytest tests >=95% branch coverage + OpenAPI parity + pip-audit)
cd backend && uv run ruff check . && uv run ruff format --check . && uv run mypy app && uv run pytest && uv run pip-audit

# Frontend (eslint + tsc + 107 Vitest tests >=95% all 4 metrics + OpenAPI parity + Next.js build + Playwright E2E)
cd frontend && npm run ci && npm run test:e2e

# Cross-stack contract-first & AI-coding CI gates (OpenAPI codegen drift + anti-shortcut guardrails + 8/8 mutants)
python scripts/guardrails.py
python scripts/mutation_gate.py
```

## How it works (plain language)

Think of the system as a bank branch with two counters. The browser talks to the **Next.js front desk** (`POST /api/quotes`) — no API key ever enters the browser. Next.js hands the ticket through an internal hatch (`BACKEND_BASE_URL`) to the **Python FastAPI BFF**, which holds the vault key (`api-key`), validates the numbers with Pydantic v2, retries transient hiccups safely using one `Idempotency-Key`, opens a circuit breaker if the vendor is down, and emits CloudWatch EMF metrics.

```mermaid
flowchart LR
  Browser["Browser (React 19)"] -->|"POST /api/quotes\n(no api-key)"| Next["Next.js 16 Standalone (:3000)\nRuntime Route Proxy · /healthz"]
  Next -->|"POST /api/quotes\nx-request-id · traceparent"| BFF["Python FastAPI BFF (:8000)\nPydantic v2 · Retry · Breaker · EMF"]
  BFF -->|"POST /v1/commission-quotes\napi-key + Idempotency-Key + traceparent"| Vendor["Vendor API (:8001 internal / HTTPS prod)\nSHA-256 Auth · 409/422 LRU · Decimal/Int Math"]
```

Interactive offline diagram: open [`docs/architecture.html`](docs/architecture.html) in any browser. Full Mermaid topology, sequence, circuit-breaker, and AWS deployment diagrams live in [`docs/architecture.md`](docs/architecture.md).

## Quality and production bar

| Layer | Verified result |
|---|---|
| **Python backend (`backend/`)** | **169 passed** (`1` Linux-only SIGTERM test skipped on Windows), **99.04 % lines / 95.28 % branches / 98.35 % combined** (`--cov-fail-under=95`), `ruff` + strict `mypy` clean, `pip-audit` **0 vulnerabilities**, 4/4 named mutants killed |
| **Next.js frontend (`frontend/`)** | **104 passed**, **100 % lines / 100 % statements / 100 % functions / 98.78 % branches** (95 % gate), ESLint + `tsc --noEmit` + Next.js 16.5.0 build pass, `npm audit` **0 vulnerabilities**, **3/3 Playwright Chromium E2E**, 4/4 named mutants killed |
| **Containers & live E2E** | Both multi-stage non-root images built (`uid=10001(appuser)` & `uid=100(nextjs)`), `hadolint` clean, live 3-container quote verified end to end |
| **Contract-first & AI CI gates** | Canonical OpenAPI 3.1 contract (`contracts/openapi.yaml`) drives `frontend/src/generated/openapi.ts` (`openapi-typescript`) + FastAPI/Pydantic parity tests (`test_openapi_contract.py`), automated `scripts/guardrails.py` (codegen drift, zero suppressions/stubs/skipped tests, browser secret-boundary), `scripts/mutation_gate.py` (**8/8** cross-stack mutants killed), and SHA-pinned **CodeQL** (`python` + `javascript-typescript`) |
| **CI/CD & AWS Terraform** | SHA-pinned GitHub Actions (`ci.yml`, `codeql.yml`, `release.yml`, `actionlint` clean), Dependabot (`uv`, `npm`, `docker`, `github-actions`), AWS ECS Fargate co-located task Terraform under `infra/` (`terraform fmt/validate` + `trivy config/fs` **0 HIGH/CRITICAL**) |

## API error contract

Every non-2xx response returns `{ "error": { "code", "message", "requestId", "details"? } }` with `Cache-Control: no-store`, `x-request-id`, and `traceparent`:

| HTTP | Code | Cause | Retried by BFF? |
|---:|---|---|---|
| `400` | `VALIDATION_ERROR` / `BAD_JSON` | Invalid payload (`details` per field) or malformed JSON | No |
| `404` / `405` | `NOT_FOUND` / `METHOD_NOT_ALLOWED` | Unknown route or wrong HTTP verb (`Allow` header set) | No |
| `413` | `PAYLOAD_TOO_LARGE` | Request body exceeds `10kb` | No |
| `502` | `UPSTREAM_ERROR` / `UPSTREAM_BAD_RESPONSE` | Non-transient vendor 4xx (e.g. bad key) or invalid 200 payload | No |
| `503` | `UPSTREAM_UNAVAILABLE` / `UPSTREAM_CIRCUIT_OPEN` | Transient vendor failure or open circuit breaker (`Retry-After` set) | Yes / Fast-fail |
| `504` | `UPSTREAM_TIMEOUT` | Vendor timed out or stalled mid-body on all attempts | Yes |
| `500` | `INTERNAL_ERROR` | Unexpected server error (no stack trace sent to browser) | No |

## Project layout

```text
backend/
  app/        bff.py, vendor.py, vendor_client.py, circuit_breaker.py, contracts.py,
              config.py, correlation.py, errors.py, health.py, logging.py, metrics.py,
              secrets.py (lazy boto3 Secrets Manager), main.py
  tests/      14 pytest modules (169+ tests, >=95% branch coverage)
  Dockerfile  Multi-stage Python 3.12-slim + uv (--extra aws), non-root appuser
frontend/
  src/app/    page.tsx, layout.tsx, healthz/route.ts, api/quotes/route.ts (runtime proxy)
  src/components/ QuoteWorkbench, QuoteForm, QuoteResult, ErrorBanner, ErrorBoundary
  src/lib/    validation.ts (Zod 4), api.ts (15s timeout), format.ts (AUD)
  e2e/        quote.spec.ts (Playwright Chromium)
  Dockerfile  Multi-stage Node 24 Alpine standalone Next.js, non-root nextjs
infra/        AWS ECS Fargate co-located task + TLS 1.3 ALB + KMS Secrets/Logs + EMF alarms
docs/         architecture.md, architecture.html, operations.md, decisions.md
```

## Documentation

- [`docs/architecture.md`](docs/architecture.md) — system topology, sequence diagram, circuit breaker, AWS co-located Fargate deployment.
- [`docs/architecture.html`](docs/architecture.html) — offline interactive diagram viewer (light/dark, path highlighting).
- [`docs/operations.md`](docs/operations.md) — configuration, probes, CloudWatch EMF Log Insights queries, incident runbook, secret rotation.
- [`docs/decisions.md`](docs/decisions.md) — ADRs covering Next.js runtime proxy, Python FastAPI BFF, lazy `boto3` Secrets Manager, and co-located ECS Fargate.
- [`infra/README.md`](infra/README.md) — Terraform validation commands and EKS mapping.

## How I used AI

I used AI coding assistants as an architecture, TDD, and verification partner: freezing a single API and resilience contract first, building the Python FastAPI backend and Next.js frontend independently under strict TDD with 95 % coverage gates and mutation verification, then integrating both into one repository with container smoke tests, CI/CD, offline-validated AWS Terraform, and operational docs. I directed all design decisions, independently ran every quality, security, and container check locally, and own every line of code.
