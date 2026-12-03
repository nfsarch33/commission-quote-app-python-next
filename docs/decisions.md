# Architecture Decision Records (Python FastAPI + Next.js)

## ADR-001: Runtime Next.js Route Handler instead of build-time `rewrites()`

- **Context:** Next.js `rewrites()` evaluates destination URLs at build/config time, which forces rebuilding container images per environment and provides no unified JSON error envelope when the backend is unreachable.
- **Decision:** Proxy `POST /api/quotes` through a dynamic App Router Route Handler (`frontend/src/app/api/quotes/route.ts`) reading `BACKEND_BASE_URL` at runtime, enforcing `redirect: "error"` and a 15 s timeout, forwarding `x-request-id`/`traceparent`, and returning the exact `CONTRACT-v2` JSON error shape on network/timeout failure.
- **Consequences:** One immutable frontend image promotes cleanly from staging to production; proxy behaviour is 100 % unit-tested in Vitest.

## ADR-002: Keep all vendor credentials and resilience policy in the Python FastAPI BFF

- **Context:** Splitting retry logic across browser, Next.js, and Python multiplies load during outages and complicates idempotency.
- **Decision:** Next.js is a thin same-origin shell and proxy with zero retries. The Python FastAPI BFF owns `VENDOR_API_KEY`, single-layer retries (2 retries, 2 s timeout, 8 s budget, `Retry-After` <= 2 s, one `Idempotency-Key`), circuit breaker, W3C `traceparent` continuation, and CloudWatch EMF emission.
- **Consequences:** One clear control plane for financial quoting logic and resilience.

## ADR-003: Lazy optional `boto3` integration for AWS Secrets Manager

- **Context:** Local development and CI should run fast without AWS credentials, while AWS deployments should support Secrets Manager lookups cleanly.
- **Decision:** Ship `boto3` as an optional `aws` dependency extra (`uv sync --extra aws` in the production container) and import it lazily inside `backend/app/secrets.py` only when `VENDOR_API_KEY_SECRET_ARN` is configured.
- **Consequences:** Fast offline tests (`pytest` in ~2 s) and real AWS SDK support in production images.

## ADR-004: Co-locate Next.js and Python BFF in one ECS Fargate task

- **Context:** Separating a single-purpose frontend and its dedicated BFF into two ECS services requires an internal ALB (extra cost, extra hop, extra TLS/SG management) before independent scaling is even needed.
- **Decision:** Run `frontend` (`:3000`) and `bff` (`:8000`) as two non-root, read-only containers in one ECS Fargate task communicating over `127.0.0.1:8000`, with `frontend` depending on `bff` `HEALTHY`.
- **Consequences:** Sub-millisecond loopback proxy latency, zero external network exposure for port `8000`, and atomic rollbacks via ECS deployment circuit breaker. Splitting into separate services or EKS Deployments later requires changing only `BACKEND_BASE_URL`.

## ADR-005: Bounded EMF metric cardinality

- **Context:** Emitting raw request paths as CloudWatch EMF dimensions turns 404 scanners into unbounded custom metric bills.
- **Decision:** Keep EMF dimensions strictly low-cardinality (`Service=bff`) and bound route labels in access logs to matched templates.
- **Consequences:** Predictable CloudWatch billing with accurate M-of-N alarms on failure rate and `p95` latency.
