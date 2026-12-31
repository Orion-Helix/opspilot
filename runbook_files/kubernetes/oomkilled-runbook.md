# Kubernetes Pod OOMKilled Runbook

- **Version:** 2.1
- **Status:** active
- **Owner:** Kubernetes Platform
- **Severity:** P1/P2

## Trigger
Use this runbook when a Pod shows `OOMKilled`, exit code `137`, or repeated memory pressure.

## Diagnosis
1. Confirm the termination reason from Pod events and container status. Do not infer OOM only from a restart count.
2. Compare `resources.requests.memory` and `resources.limits.memory` with the container working set over the previous 30 minutes.
3. Check whether the increase is a short burst or a persistent upward trend. Persistent growth requires application-level leak analysis.
4. Check recent release/change records before changing limits.

## Mitigation
- If memory pressure is caused by a verified traffic burst and headroom is available, a temporary limit increase may be proposed after service-owner approval.
- If memory usage grows continuously, prioritize heap/profile investigation and rollback of the suspect release.
- Deleting/restarting Pods is not a root-cause fix and must not be the first recommendation.

## Validation
Observe restart count, working set, OOM events, and error rate for at least 15 minutes after mitigation.
