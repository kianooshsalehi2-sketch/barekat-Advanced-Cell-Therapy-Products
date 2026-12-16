#!/usr/bin/env python3
"""Repeatable concurrent smoke benchmark for CellForge's aggregate research API."""

from __future__ import annotations

import argparse
import concurrent.futures
import http.client
import json
import math
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit


def percentile(values: list[float], quantile: float) -> float:
    if not values:
        raise ValueError("percentile requires at least one observation")
    if not 0 < quantile <= 1:
        raise ValueError("quantile must be in (0, 1]")
    ordered = sorted(values)
    rank = max(1, math.ceil(quantile * len(ordered)))
    return ordered[rank - 1]


def validate_payload(payload: dict[str, Any]) -> None:
    if payload.get("product") != "CellForge":
        raise ValueError("Unexpected product in aggregate research API response")
    if payload.get("clinical_use") is not False:
        raise ValueError("Aggregate research response must explicitly prohibit clinical use")
    if payload.get("patient_level_data_returned") is not False:
        raise ValueError("Aggregate research response must not expose patient-level rows")
    if "patient_predictions" in payload:
        raise ValueError("Aggregate research response leaked patient predictions")
    metrics = payload.get("holdout_metrics")
    if not isinstance(metrics, dict) or not isinstance(metrics.get("roc_auc"), (int, float)):
        raise ValueError("Aggregate research response lacks valid holdout metrics")


def _validate_target(url: str):
    """Allow only the known local Compose aggregate endpoint (no external URLs)."""
    try:
        parsed = urlsplit(url)
        port = parsed.port
    except ValueError as exc:
        raise ValueError("Invalid performance-test URL") from exc
    if (
        parsed.scheme != "http"
        or (parsed.hostname or "").lower() not in {"127.0.0.1", "localhost"}
        or port != 8000
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or parsed.path != "/api/v1/ml/research/cohorts/GSE325315/validation"
    ):
        raise ValueError(
            "Performance smoke target must be the fixed local Compose aggregate endpoint"
        )
    return parsed


def _request(url: str, timeout: float) -> tuple[float, int, str | None]:
    started = time.perf_counter()
    connection = None
    try:
        parsed = _validate_target(url)
        connection = http.client.HTTPConnection(parsed.hostname, parsed.port, timeout=timeout)
        connection.request(
            "GET",
            parsed.path,
            headers={
                "Accept": "application/json",
                "User-Agent": "CellForge-performance-smoke/1.0",
            },
        )
        response = connection.getresponse()
        status = response.status
        body = response.read()
        elapsed_ms = (time.perf_counter() - started) * 1000
        if status != 200:
            return elapsed_ms, status, f"HTTP {status}"
        payload = json.loads(body.decode("utf-8"))
        validate_payload(payload)
        return elapsed_ms, status, None
    except (OSError, http.client.HTTPException, json.JSONDecodeError, ValueError) as exc:
        elapsed_ms = (time.perf_counter() - started) * 1000
        return elapsed_ms, 0, f"{type(exc).__name__}: {exc}"
    finally:
        if connection is not None:
            connection.close()


def run_benchmark(
    url: str, requests: int, concurrency: int, timeout: float, max_p95_ms: float
) -> dict[str, Any]:
    if requests < 10 or concurrency < 1 or concurrency > requests:
        raise ValueError("Use at least 10 requests and concurrency between 1 and request count")

    warmups = [_request(url, timeout) for _ in range(3)]
    if any(error for _, _, error in warmups):
        raise RuntimeError(f"Aggregate API warm-up failed: {warmups}")

    started = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as pool:
        results = list(pool.map(lambda _: _request(url, timeout), range(requests)))
    wall_seconds = time.perf_counter() - started

    latencies = [item[0] for item in results]
    failures = [
        {"status": status, "error": error, "latency_ms": round(latency, 3)}
        for latency, status, error in results
        if error is not None
    ]
    p95 = percentile(latencies, 0.95)
    report = {
        "schema_version": 1,
        "product": "CellForge",
        "endpoint": url,
        "executed_at_utc": datetime.now(timezone.utc).isoformat(),
        "requests": requests,
        "concurrency": concurrency,
        "successful_requests": requests - len(failures),
        "failed_requests": len(failures),
        "failure_rate": len(failures) / requests,
        "latency_ms": {
            "min": round(min(latencies), 3),
            "median": round(statistics.median(latencies), 3),
            "p95": round(p95, 3),
            "max": round(max(latencies), 3),
        },
        "wall_time_seconds": round(wall_seconds, 3),
        "throughput_requests_per_second": round(requests / wall_seconds, 3),
        "clinical_use": False,
        "patient_level_data_returned": False,
        "acceptance": {
            "zero_failed_requests": len(failures) == 0,
            "p95_within_limit": p95 <= max_p95_ms,
            "p95_limit_ms": max_p95_ms,
            "status": "PASS" if not failures and p95 <= max_p95_ms else "FAIL",
        },
        "failures": failures[:10],
    }
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--url",
        default="http://127.0.0.1:8000/api/v1/ml/research/cohorts/GSE325315/validation",
    )
    parser.add_argument("--requests", type=int, default=80)
    parser.add_argument("--concurrency", type=int, default=8)
    parser.add_argument("--timeout", type=float, default=10.0)
    parser.add_argument("--max-p95-ms", type=float, default=2500.0)
    parser.add_argument("--output", type=Path, default=Path("artifacts/performance_smoke.json"))
    args = parser.parse_args()

    report = run_benchmark(
        args.url, args.requests, args.concurrency, args.timeout, args.max_p95_ms
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, sort_keys=True))
    if report["acceptance"]["status"] != "PASS":
        raise SystemExit("CellForge performance smoke acceptance failed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
