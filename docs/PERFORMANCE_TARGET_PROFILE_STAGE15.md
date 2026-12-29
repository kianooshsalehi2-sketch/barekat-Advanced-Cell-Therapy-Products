# Performance target profile and prediction limits

**Status: production target environment not supplied. No production throughput or latency prediction is currently defensible.**

## Environment actually measured

The latest available supporting-software CI artifact at the time of this document is TRL-5 evidence from run `50246286561`, commit `4eac64d17c820d233c153e66b229a5005cbf4d35`. Its `S2` measurement was:

| Measurement | Measured | Interpretation |
|---|---:|---|
| `/therapy/plan` p95 | 0.0459 s | Hermetic FastAPI/TestClient software-check harness |
| Plans exercised | 30 | Small functional workload, not a capacity test |
| End-to-end plan success | 100% | Functional harness result |
| Concurrent-request success | 100% | Harness result; concurrency level not recorded |
| CI acceptance ceiling | 2.0 s p95 | Engineering threshold, not a production SLO |

This is **not** a measurement of the integrated production stack. The report's system checks use SQLite and local storage/TestClient rather than a production-grade PostgreSQL service, remote Redis/Celery broker, remote S3 object store, real network hops, or a separately scaled worker. The 45.9 ms value is not transferable as a production response-time estimate.

## What CI currently exercises

- A synthetic 1,000-row cohort is generated and used to train the research-only v2 smoke-test model.
- Docker verifies loading and inference for that artifact.
- The staging Compose workflow brings up PostgreSQL, Redis, MinIO-compatible object storage, API and worker, applies migrations, checks readiness, creates a staging patient and plan, validates object-storage prefixes and checks Celery worker control-plane response.
- The supporting TRL harness exercises 30 plans and synthetic cohorts; it does not measure sustained throughput or a production database's IOPS/connection pool.
- The CI runner is GitHub-hosted `ubuntu-latest`; exact vCPU/RAM of the runner used for each historical run was not captured in the older artifact. New lifecycle evidence should record actual runner CPU/RAM/Docker versions, but that still does not describe the target production host.

## Production environment facts still required

The repository contains no verified production host/cloud deployment specification. The following fields are therefore **unknown**, not assumed:

| Required input | Current value |
|---|---|
| API/worker vCPU and RAM | Not supplied |
| PostgreSQL service/SKU, vCPU, RAM, IOPS, storage class | Not supplied |
| PostgreSQL topology, HA/failover and connection limits | Not supplied |
| Redis/Celery topology, persistence and connection limits | Not supplied |
| S3 provider, region, latency and throughput limits | Not supplied |
| Network region/RTT between API, DB, Redis and object storage | Not supplied |
| Expected concurrent users, requests/sec and plans/day | Not supplied |
| Payload sizes, expected patient/object growth and retention | Not supplied |
| Availability and latency SLOs | Not approved |

## Representative production benchmark required

Run against the intended deployment shape—not TestClient—and record the exact infrastructure configuration with every result:

1. Warm-up, then steady-state tests at 1, 10, 25, 50 and 100 concurrent virtual users (or the approved expected peak, whichever is higher), with a 30-minute steady-state phase and a 2-hour soak phase.
2. Workload mix: public research-profile read/write, CAR design, one end-to-end therapy plan, simulation/protocol creation, model inference, audit read, object upload/download, and asynchronous Celery tasks. Include realistic request bodies and object sizes without using real PHI in load tests.
3. Report throughput (successful requests/sec and plans/hour), p50/p95/p99 latency per endpoint, error/timeout rate, queue wait and task completion latency, DB pool saturation/slow queries, Redis memory/latency, S3 request latency, CPU, RSS, disk I/O, network RTT, and worker concurrency.
4. Repeat at least three times per load level after a clean deployment and after one planned component restart. Report confidence intervals or run-to-run spread, not only the best run.
5. Compare peak measured load to the agreed peak forecast. A proposed planning guardrail is to keep sustained CPU and database connection utilization below 70% at expected peak, and demonstrate at least 30% headroom in measured throughput before accepting the target. This is a proposed engineering guardrail, not an observed result or current SLO.

## What can be said about CI headroom

Within the hermetic CI harness only, 0.0459 s p95 is 1.9541 s below the 2.0 s engineering ceiling (97.7% below the ceiling). Because the environments and workload differ, this is **not** a production safety margin and must not be used to size or promise a service capacity.

**Release decision:** production performance remains unverified until the target infrastructure and peak workload are supplied and the benchmark above is run there.
