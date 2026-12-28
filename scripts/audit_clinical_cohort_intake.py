#!/usr/bin/env python3
"""Audit development/external CD19 cohort CSVs without fitting a clinical model."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import pandas as pd

from barekat_cell_therapy.ml.clinical_data_contract import (
    validate_independent_cd19_cohorts,
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--development-csv", type=Path, required=True)
    parser.add_argument("--external-csv", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=Path("clinical-cohort-intake-audit.json"))
    args = parser.parse_args()

    development = pd.read_csv(args.development_csv, dtype={"Patient_ID": "string"})
    external = pd.read_csv(args.external_csv, dtype={"Patient_ID": "string"})
    report = validate_independent_cd19_cohorts(development, external)
    report["input_files"] = {
        "development": {
            "path": str(args.development_csv),
            "sha256": hashlib.sha256(args.development_csv.read_bytes()).hexdigest(),
            "bytes": args.development_csv.stat().st_size,
        },
        "external_validation": {
            "path": str(args.external_csv),
            "sha256": hashlib.sha256(args.external_csv.read_bytes()).hexdigest(),
            "bytes": args.external_csv.stat().st_size,
        },
    }
    report["purpose"] = "schema/independence intake gate; no model training or performance claims"
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
