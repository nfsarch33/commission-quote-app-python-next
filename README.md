# Commission Quote App (Python FastAPI · Next.js 16 · React 19)

[![CI](https://github.com/nfsarch33/commission-quote-app-python-next/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/nfsarch33/commission-quote-app-python-next/actions/workflows/ci.yml)
[![CodeQL](https://github.com/nfsarch33/commission-quote-app-python-next/actions/workflows/codeql.yml/badge.svg?branch=main)](https://github.com/nfsarch33/commission-quote-app-python-next/actions/workflows/codeql.yml)
[![Release](https://github.com/nfsarch33/commission-quote-app-python-next/actions/workflows/release.yml/badge.svg?branch=main)](https://github.com/nfsarch33/commission-quote-app-python-next/actions/workflows/release.yml)

Generates loan commission quotes from a **Next.js 16 (React 19 + TypeScript)** frontend through a **Python 3.12 (FastAPI + Pydantic v2 + httpx)** Backend-for-Frontend (BFF) to a simulated third-party vendor API, keeping the vendor API key strictly on the backend.

## Start here (pick one)

1. **Run it in 60 seconds (Docker/Podman):** copy `.env.example`, run `docker compose up --build`, open [http://localhost:3000](http://localhost:3000).
2. **Verify all gates locally:** run backend `pytest` + frontend `npm run ci` + `python scripts/guardrails.py` + `python scripts/mutation_gate.py`.
3. **See how it works visually:** open [`docs/architecture.html`](docs/architecture.html) in any browser (offline, interactive).
4. **Operate or triage it:** read [`docs/operations.md`](docs/operations.md).
5. **Check why choices were made:** read [`docs/decisions.md`](docs/decisions.md) (ADR-001 to ADR-006).

## Quick start (Docker / Podman — 2 commands)

```bash
cp .env.example .env
docker compose up --build
```

1. Open [http://localhost:3000](http://localhost:3000).
2. Enter a loan amount (`1,000`–`10,000,000`), term (`1`–`360` months), and risk band (`LOW`, `MEDIUM`, `HIGH`).
3. Click **Generate Quote** — you get an AUD commission quote plus a request reference ID.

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

### Verify all quality gates

```bash
# 1. Backend (ruff + mypy strict + 172 pytest tests 98.32% combined coverage + OpenAPI parity + pip-audit)
cd backend && uv run ruff check . && uv run ruff format --check . && uv run mypy app && uv run pytest && uv run pip-audit

# 2. Frontend (eslint + tsc + 107 Vitest tests >=95% all 4 metrics + OpenAPI parity + Next.js build + Playwright E2E)
cd frontend && npm run ci && npm run test:e2e

# 3. Cross-stack contract-first & AI-coding CI gates (OpenAPI codegen drift + anti-shortcut guardrails + 8/8 mutants)
python scripts/guardrails.py
python scripts/mutation_gate.py
```

## How it works (plain English)

**What it does:** Turns three loan inputs into an exact commission quote while keeping the vendor API key locked inside the Python backend — never in the browser or Next.js client bundle.

**The analogy:** Picture a **bank branch with two counters and a vault**.

1. **You (the browser)** hand a loan slip to the **Next.js front desk** (`POST /api/quotes`). No secret ever touches your browser.
2. **Next.js passes the slip through a locked internal hatch** (`BACKEND_BASE_URL`) to the **Python FastAPI BFF**, forwarding your tracking number (`x-request-id` + `traceparent`).
3. **The Python BFF checks every number** against the shared contract (`contracts/openapi.yaml` + Pydantic v2), grabs the vault key (`api-key`), and calls the **pricing desk (Vendor API)**.
4. **If the vendor hiccups or stalls**, Python's own retries (up to 2, bounded by a total per-attempt `asyncio.timeout`) reuse one `Idempotency-Key` so retries of the same server call do not double-quote (clicking **Try again** in the UI starts a new request with a fresh key). Five straight vendor failures trip a 10-second circuit breaker.
5. **The quote comes back** with `Cache-Control: no-store` while Python emits structured logs and CloudWatch EMF metrics.

**Why it matters:** Frontend deploys never carry secrets, retries live in exactly one layer (no retry storms), and both Python and TypeScript stay locked to one OpenAPI 3.1 contract.

```mermaid
flowchart LR
  Browser["Browser (React 19)"] -->|"POST /api/quotes\n(no api-key)"| Next["Next.js 16 Standalone (:3000)\nRuntime Route Proxy · /healthz"]
  Next -->|"POST /api/quotes\nx-request-id · traceparent"| BFF["Python FastAPI BFF (:8000)\nPydantic v2 · Retry · Breaker · EMF"]
  BFF -->|"POST /v1/commission-quotes\napi-key + Idempotency-Key + traceparent"| Vendor["Vendor API (:8001 internal / HTTPS prod)\nHMAC-SHA256 Auth · 409/422 LRU · Integer Math"]
```

Full Mermaid diagrams (topology, sequence, co-located AWS Fargate): [`docs/architecture.md`](docs/architecture.md) · Interactive viewer: [`docs/architecture.html`](docs/architecture.html).

## Beyond the brief

The core application is the Next.js form and runtime proxy (`frontend/`), the Python FastAPI BFF holding `api-key` (`backend/app/`), the mock vendor, and the core unit/integration test suites.

Optional production extras included beyond a minimal take-home: AWS ECS Fargate Terraform (`infra/`, validated offline only), GHCR image release workflow (`.github/workflows/release.yml`), CodeQL SAST, automated guardrail and 8-mutant CI gates (`scripts/`), circuit breaker, lazy `boto3` Secrets Manager loader, and CloudWatch EMF metrics.

## Repository history and structure

The work was built iteratively with AI assistance, then reorganised into reviewable stages (design, contract, stubs, tests, implementation, CI, and follow-up fixes). The stage commits show the structure of the codebase, not the chronological order the work was originally done in.

1. **Designs & architecture** — diagrams, interactive HTML viewer, ADRs, and operations runbook.
2. **Contract (API)** — OpenAPI 3.1.0 spec (`contracts/openapi.yaml`), `openapi-typescript` frontend types, Pydantic v2 models, and Zod 4 validators.
3. **Stubs & server shells** — compilable FastAPI BFF/vendor stubs and Next.js proxy/UI stubs.
4. **Test suites** — 15 backend pytest modules and 13 frontend Vitest suites.
5. **Implementation** — Python FastAPI BFF, mock vendor, and Next.js frontend.
6. **Validation & CI/CD** — Playwright E2E, non-root Dockerfiles, 3-service compose, AWS ECS Fargate Terraform, guardrails, 8-mutant gate, CodeQL, and SHA-pinned Actions.
7. **Fixes & plain-English docs** — container CVE/UID hardening, total `asyncio.timeout`, `try/finally` half-open probe release, local-only `/readyz`, live CI/CodeQL/diagram fixes, ADR-006, and plain-English documentation.

## Quality and verified checks

| Layer | Verified result |
|---|---|
| **Python backend (`backend/`)** | **172 passed** (`1` Linux-only SIGTERM test skipped on Windows), **99.02 % lines / 95.15 % branches / 98.32 % combined** (`--cov-fail-under=95`), `ruff` + strict `mypy` clean, `pip-audit` **0 vulnerabilities** |
| **Next.js frontend (`frontend/`)** | **107 passed**, **100 % lines / 100 % statements / 100 % functions / 98.78 % branches** (95 % gate), ESLint + `tsc --noEmit` + Next.js 16.5.0 build pass, `npm audit` **0 vulnerabilities**, **3/3 Playwright Chromium E2E** |
| **Containers & live E2E** | Both multi-stage non-root images built (`10001:10001` & `1001:1001`), `hadolint` clean, 0 HIGH/CRITICAL Trivy image CVEs, live 3-container quote verified end to end |
| **Contract-first & AI CI gates** | Canonical OpenAPI 3.1 contract (`contracts/openapi.yaml`) drives `frontend/src/generated/openapi.ts` + FastAPI/Pydantic parity tests, `scripts/guardrails.py` (codegen drift, zero suppressions/stubs/skipped tests, browser bundle boundary), `scripts/mutation_gate.py` (**8/8** cross-stack mutants killed), and SHA-pinned **CodeQL** (`python` + `javascript-typescript`) |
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
contracts/    openapi.yaml                    Canonical OpenAPI 3.1.0 API & error contract
scripts/      guardrails.py,                  Codegen drift, anti-shortcut, built-bundle boundary scan,
              mutation_gate.py                and 8-mutant cross-stack CI smoke gate
backend/
  app/        bff.py, vendor.py, vendor_client.py, circuit_breaker.py, contracts.py,
              config.py, correlation.py, errors.py, health.py, logging.py, metrics.py,
              secrets.py (lazy boto3 Secrets Manager), main.py
  tests/      15 pytest modules (172 tests, 98.32% combined coverage + OpenAPI parity)
  Dockerfile  Multi-stage Python 3.12-slim + uv (--extra aws), non-root 10001:10001
frontend/
  src/generated/ openapi.ts                   Generated from contracts/openapi.yaml (never hand-edited)
  src/app/    page.tsx, layout.tsx, healthz/route.ts, api/quotes/route.ts (runtime proxy)
  src/components/ QuoteWorkbench, QuoteForm, QuoteResult, ErrorBanner, ErrorBoundary
  src/lib/    validation.ts (Zod 4), api.ts (15s timeout), format.ts (AUD), contract.test.ts
  e2e/        quote.spec.ts (Playwright Chromium)
  Dockerfile  Multi-stage Node 24 Alpine standalone Next.js, non-root 1001:1001
infra/        AWS ECS Fargate co-located task + TLS 1.3 ALB + KMS Secrets/Logs + EMF alarms
docs/         architecture.md, architecture.html, operations.md, decisions.md
```

<!-- FOUNDER: confirm or edit before sending -->
## How I used AI

AI coding agents wrote most of the Python backend, Next.js frontend, tests, CI workflows, Terraform configuration, and documentation under my direction. I set the architecture boundaries (Next.js runtime proxy, Python FastAPI BFF holding the vendor key, shared OpenAPI 3.1 contract, retry/timeout/idempotency rules, and 95 % test coverage), prompted independent reviews, and reviewed the resulting design and trade-offs. Production extras listed under **Beyond the brief** were added with AI assistance to illustrate full-stack deployment patterns.

---

*Companion implementation: a TypeScript (Node/Express 5 + React 18) version sharing the same OpenAPI 3.1 contract lives at [`nfsarch33/commission-quote-app`](https://github.com/nfsarch33/commission-quote-app).*
