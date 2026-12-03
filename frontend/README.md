# Commission Quote frontend

A Next.js (App Router) single-page tool that submits loan details to the
backend quote service and shows the resulting commission quote. The UI
validates input against the same rules as the backend, announces results
and errors to assistive technology, and degrades readably when the quote
service is unavailable.

## Stack

- Next.js 16 (App Router, `output: "standalone"`), React 19, TypeScript 5.9 (`strict`, `noUncheckedIndexedAccess`)
- zod 4 for request and response parsing
- vitest 5 + @vitest/coverage-v8, @testing-library/react, jsdom
- Playwright for end-to-end smoke tests (Chromium)
- ESLint 9 flat config via `eslint-config-next`

## Requirements

- Node.js 24 (development was verified on 24.18.0)

## Install

```bash
npm ci
```

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `BACKEND_BASE_URL` | `http://127.0.0.1:8000` | Base URL of the backend quote service. Read at request time by the `/api/quotes` route handler; never baked in at build time and never exposed to the browser. |

Example:

```bash
BACKEND_BASE_URL=http://bff.internal:3000 npm run build && BACKEND_BASE_URL=http://bff.internal:3000 npm run start
```

## Develop, test, build

```bash
npm run dev            # Next dev server on http://localhost:3000
npm run lint           # ESLint 9
npm run typecheck      # tsc --noEmit
npm run test           # vitest (unit + component)
npm run test:coverage  # vitest with coverage thresholds (95% on lines, statements, functions, branches)
npm run ci             # lint + typecheck + coverage + build
```

## End-to-end smoke tests

The Playwright suite runs against the production build (`npm run start`)
and mocks `/api/quotes` with `page.route`, so no backend is needed:

```bash
npm run build
npm run test:e2e
```

If the Chromium browser is missing, install it once:

```bash
npx playwright install chromium
```

## Build and run in Docker

```bash
docker build -t commission-quote-frontend .
docker run --rm -p 3000:3000 -e BACKEND_BASE_URL=http://host.docker.internal:8000 commission-quote-frontend
```

The image is multi-stage (`node:24.18.0-alpine`), runs as the non-root
`nextjs` user, serves the compiled standalone output, exposes 3000, and
health-checks `http://127.0.0.1:3000/healthz`.

## Endpoints

- `GET /healthz` — liveness; always `200 {"status":"ok"}` with `Cache-Control: no-store`. It never probes the backend, so an outage cannot cause restart cascades.
- `POST /api/quotes` — server-side proxy to `${BACKEND_BASE_URL}/api/quotes`. Forwards `content-type`, `x-request-id` and `traceparent`; echoes `x-request-id`, `traceparent`, `retry-after` and `content-type` back with `Cache-Control: no-store`. Network failure maps to `503 UPSTREAM_UNAVAILABLE` and timeout to `504 UPSTREAM_TIMEOUT` in the shared error shape. Non-POST methods get `405` with `Allow: POST`.

Every response carries `X-Content-Type-Options: nosniff`,
`Referrer-Policy: no-referrer` and `X-Frame-Options: DENY`; the
`x-powered-by` header is disabled.
