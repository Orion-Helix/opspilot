# HTTP 502 Bad Gateway Runbook

- **Version:** 2.4
- **Status:** active
- **Owner:** Network & Gateway

## Triage
1. Confirm whether the 502 is produced by edge gateway, Ingress/Nginx, or the upstream application.
2. Compare gateway upstream error logs with application 5xx and latency metrics.
3. Check service endpoint health, DNS resolution, connection reset, and upstream timeout.
4. If only one release revision is affected, correlate with Release & Change records.

## Output expectation
The incident response must distinguish gateway-layer evidence from application-layer evidence and cite the corresponding runbooks.
