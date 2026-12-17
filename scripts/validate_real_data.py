#!/usr/bin/env python3
"""Verify immutable real-data snapshots against their provenance manifest.

This utility validates file integrity and tabular shape only. It does not
harmonize labels, combine cohorts, fit models, or assert clinical validity.
"""
from __future__ import annotations

import csv
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = REPO_ROOT / "data" / "real" / "manifest.json"


def audit_dataset(root: Path, dataset: dict[str, Any]) -> dict[str, Any]:
    path = root / dataset["file"]
    if not path.is_file():
        raise FileNotFoundError(f"Dataset file not found: {path}")

    payload = path.read_bytes()
    actual_sha256 = hashlib.sha256(payload).hexdigest()
    if actual_sha256 != dataset["sha256"]:
        raise ValueError(f"SHA-256 mismatch for {dataset['id']}")
    if len(payload) != dataset["bytes"]:
        raise ValueError(f"Byte-size mismatch for {dataset['id']}")

    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        headers = reader.fieldnames or []
        rows = list(reader)

    if len(rows) != dataset["records_in_file"]:
        raise ValueError(f"Record-count mismatch for {dataset['id']}")
    if len(headers) != dataset["columns"]:
        raise ValueError(f"Column-count mismatch for {dataset['id']}")

    outcome_column = dataset["outcome_column"]
    observed_labels = Counter((row.get(outcome_column) or "") for row in rows)
    expected_labels = dataset["outcome_values"]
    if dict(observed_labels) != expected_labels:
        raise ValueError(f"Outcome-count mismatch for {dataset['id']}")

    return {
        "dataset_id": dataset["id"],
        "sha256": actual_sha256,
        "bytes": len(payload),
        "records": len(rows),
        "columns": len(headers),
        "outcome_counts": dict(observed_labels),
        "integrity": "PASS",
        "harmonization": "NOT_PERFORMED",
        "model_training": "NOT_PERFORMED",
    }


def main() -> int:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    results = [
        audit_dataset(REPO_ROOT, dataset)
        for dataset in manifest["datasets"]
    ]
    print(json.dumps(results, indent=2, sort_keys=True))
    print("Raw-data integrity passed. No harmonization or model training performed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
