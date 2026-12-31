# MySQL Connection Timeout / Pool Exhaustion Runbook

- **Version:** 3.0
- **Status:** active
- **Owner:** Database Platform

## Scope
For `connect timeout`, `too many connections`, pool exhaustion, or sudden connection wait growth.

## Diagnosis
1. Confirm whether the symptom affects one application, one zone, or all clients.
2. Compare application pool `active/idle/wait` metrics with database `Threads_connected` and `max_connections`.
3. Inspect long-running transactions and connection leaks before raising `max_connections`.
4. If multiple services fail simultaneously, check Network & Gateway evidence and DNS/route health.

## Risk controls
Killing sessions, restarting the database, or changing `max_connections` requires DBA approval. Prefer fixing a leaking client pool when evidence points to the application.
