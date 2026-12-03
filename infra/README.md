# AWS Infrastructure (`infra/`)

Terraform stack for running the **Next.js frontend + Python FastAPI BFF** on **AWS ECS Fargate** behind a **TLS 1.3 Application Load Balancer**.

> **Scope note:** Validated offline (`terraform fmt`, `terraform validate`, `trivy config`) and never auto-applied unless `AWS_DEPLOY_ENABLED=true` is enabled in a protected `production` environment.

## Why co-locate Next.js and Python BFF in one Fargate task

- Next.js proxies `/api/quotes` to `http://127.0.0.1:8000` over task-local loopback (< 0.2 ms), eliminating an internal load balancer and keeping port `8000` unreachable from outside the task.
- `dependsOn` (`bff` `HEALTHY`) ensures the Next.js container starts only after the Python BFF answers `/healthz`.
- Both containers scale together with ALB traffic and share one deployment circuit breaker with automatic rollback.
- Both containers run non-root (`appuser` / `nextjs`) with `readonlyRootFilesystem = true` and `stopTimeout = 15`.

## Local validation (no AWS credentials needed)

```bash
terraform -chdir=infra fmt -check -diff
terraform -chdir=infra init -backend=false
terraform -chdir=infra validate
trivy config infra --severity HIGH,CRITICAL --exit-code 1
```

## Mapping to EKS estates

The same two container images map cleanly to a multi-container Kubernetes `Pod` (or separate `Deployment` + `ClusterIP Service` when frontend and backend scale independently), External Secrets Operator + IRSA/Pod Identity for `VENDOR_API_KEY`, and AWS Load Balancer Controller `Ingress`.
