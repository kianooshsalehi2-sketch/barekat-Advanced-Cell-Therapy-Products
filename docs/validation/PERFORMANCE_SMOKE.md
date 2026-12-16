# CellForge operational performance smoke test

This is a deterministic contract-and-load smoke test for the aggregate GSE325315 validation endpoint. It runs only in an isolated development Compose stack with a public/de-identified research report. It sends GET requests only and does not expose or create patient-level predictions. The target URL is restricted in code to the fixed localhost:8000 aggregate endpoint; arbitrary hosts, schemes, ports, paths, credentials and query strings are rejected.

Default CI profile: 80 requests, 8 concurrent requests, 10-second per-request timeout, zero allowed failures, and a 2.5-second p95 latency ceiling. The ceiling is a CI smoke threshold, not a production SLA. No claim about throughput under production-like scale is made.
