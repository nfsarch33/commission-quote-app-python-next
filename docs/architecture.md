# Architecture (Python FastAPI + Next.js)

> For an interactive offline viewer with path tracing and light/dark themes, open [`architecture.html`](architecture.html) in any browser.

## 1. System topology

```mermaid
flowchart LR
  subgraph Browser["Client Browser"]
    UI["Next.js / React 19 UI\nQuoteWorkbench · QuoteForm · ErrorBoundary"]
    API["src/lib/api.ts\n15s AbortSignal.timeout"]
    UI --> API
  end

  subgraph Next["Next.js 16 Standalone Server (:3000)"]
    PROXY["Route Handler POST /api/quotes\nRuntime BACKEND_BASE_URL · redirect:'error'\nForwards x-request-id & traceparent"]
    NH["GET /healthz"]
  end

  subgraph BFF["Python 3.12 FastAPI BFF (:8000, internal)"]
    MW["Security Headers + CSP\nx-request-id · W3C traceparent"]
    VAL["Pydantic v2 Validation\n10kb cap · strict types"]
    CB["Circuit Breaker\n5 fails -> 10s open -> half-open"]
    VC["httpx Async VendorClient\n2s timeout · 2 retries · 8s budget\nfollow_redirects=False · Retry-After <=2s"]
    SEC["app/secrets.py\nEnv or lazy boto3 Secrets Manager"]
    TEL["Structured JSON + CloudWatch EMF\n/healthz · /readyz"]
    MW --> VAL --> VC
    VC --> CB
    SEC -.-> VC
    MW -.-> TEL
  end

  subgraph Vendor["Commission Vendor (:8001 internal / HTTPS prod)"]
    AUTH["SHA-256 hmac.compare_digest\n401 + WWW-Authenticate before parse"]
    IDEM["Bounded LRU Idempotency\n200 replay · 409 in-flight · 422 reused"]
    PRICE["Integer Cents x Basis Points\nHalf-up rounding"]
    AUTH --> IDEM --> PRICE
  end

  API -->|"POST /api/quotes\n(no secrets)"| PROXY
  PROXY -->|"HTTP loopback / internal"| MW
  VC -->|"POST /v1/commission-quotes\napi-key + Idempotency-Key + traceparent"| AUTH
```

## 2. Quote request, retry, and idempotency sequence

```mermaid
sequenceDiagram
  autonumber
  actor Broker as Browser (React 19)
  participant Next as Next.js (/api/quotes)
  participant BFF as Python BFF (:8000)
  participant CB as Circuit Breaker
  participant Vendor as Vendor API

  Broker->>Next: POST /api/quotes {loanAmount, loanTermInMonths, riskBand}
  Next->>BFF: Proxy POST /api/quotes (runtime BACKEND_BASE_URL, x-request-id, traceparent)
  BFF->>BFF: Validate payload with Pydantic v2
  BFF->>CB: allow_request()
  alt Circuit OPEN
    CB-->>BFF: retry_after seconds
    BFF-->>Next: 503 UPSTREAM_CIRCUIT_OPEN + Retry-After
    Next-->>Broker: 503 JSON + Retry-After (Cache-Control: no-store)
  else Circuit CLOSED or HALF-OPEN
    BFF->>Vendor: Attempt 1 (api-key, Idempotency-Key=K, traceparent)
    alt Transient failure (503 / 500 / 429 / 408 / 409 / timeout / mid-stream error)
      Vendor-->>BFF: 503 + Retry-After: 1 (or 2s timeout)
      BFF->>BFF: Honour Retry-After (<=2s) or 200ms+jitter within 8s budget
      BFF->>Vendor: Attempt 2 (same Idempotency-Key=K)
      Vendor-->>BFF: 200 QuoteResponse (replayed or priced)
      BFF->>CB: record_success()
      BFF->>BFF: Emit structured JSON log + CloudWatch EMF envelope
      BFF-->>Next: 200 QuoteResponse
      Next-->>Broker: 200 QuoteResponse (Cache-Control: no-store)
    else Non-transient 4xx (e.g. 401 bad key)
      Vendor-->>BFF: 401 UNAUTHORIZED
      BFF-->>Next: 502 UPSTREAM_ERROR (no retry; cause logged server-side)
      Next-->>Broker: 502 UPSTREAM_ERROR + requestId
    end
  end
```

## 3. AWS deployment topology (co-located ECS Fargate task)

```mermaid
flowchart TB
  User["Broker Browser"] -->|"HTTPS :443 (TLS 1.3)\nHTTP :80 -> 301"| ALB["Public ALB\ndrop_invalid_header_fields=true"]
  subgraph Task["ECS Fargate Task (Private Subnets, 2+ AZs, autoscale 2..4)"]
    FE["Next.js Standalone (:3000)\nUSER nextjs · readonlyRootFilesystem\ndependsOn bff HEALTHY"]
    PY["Python FastAPI BFF (:8000)\nUSER appuser · readonlyRootFilesystem\nLOG_FORMAT=emf · stopTimeout=15s"]
    FE -->|"127.0.0.1:8000\n(<0.2ms loopback)"| PY
  end
  ALB -->|"HTTP :3000"| FE
  SM["Secrets Manager (KMS CMK)"] -.->|"ECS secrets.valueFrom\n+ optional boto3 task role"| PY
  PY -->|"HTTPS :443"| ExtVendor["External Vendor API"]
  PY -->|"awslogs + EMF"| CW["CloudWatch Logs (KMS)\nM-of-N Alarms + Dashboard"]
  FE -->|"awslogs"| CW
```
