# CrashLoopBackOff Triage Runbook

- **Version:** 1.8
- **Status:** active
- **Owner:** Kubernetes Platform

## Diagnosis order
1. Inspect container exit code and the previous container log.
2. Check missing ConfigMap/Secret, invalid command/args, probe failures, and dependency readiness.
3. Compare the failing Deployment revision with the latest successful revision.
4. If the failure started immediately after release, use the release rollback SOP instead of repeated restarts.

## Guardrails
Do not delete ConfigMaps, Secrets, PVCs, or production workloads as an automated action. Destructive actions require explicit human approval and a rollback plan.
