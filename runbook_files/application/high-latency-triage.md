# Application High Latency Triage Runbook

- **Version:** 2.0
- **Status:** active
- **Owner:** Application Services

Check request latency by endpoint, thread/worker pool saturation, downstream dependency latency, recent release changes, error rate, and resource saturation. When the bottleneck is a dependency, route to the owning service domain and preserve the evidence chain.
