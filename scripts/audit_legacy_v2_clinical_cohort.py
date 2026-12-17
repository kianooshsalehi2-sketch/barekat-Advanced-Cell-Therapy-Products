#!/usr/bin/env python3
"""Audit exact legacy CellForge v2 clinical-cohort compatibility without fitting a model."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import pandas as pd

from barekat_cell_therapy.ml.clinical_data_contract import (
    validate_independent_v2_cohorts,
    validate_legacy_v2_clinical_cohort,
)


def _file_record(path: Path) -> dict:
    raw = path.read_bytes()
    return {
        "path": str(path),
        "bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--development-csv", type=Path, required=True)
    parser.add_argument("--external-csv", type=Path)
    parser.add_argument("--identity-attestation-reference")
    parser.add_argument("--identity-attestation-issuer")
    parser.add_argument("--out", type=Path, default=Path("v2-clinical-intake-audit.json"))
    args = parser.parse_args()

    for candidate in (args.development_csv, args.external_csv):
        if candidate is not None and not candidate.is_file():
            parser.error(f"Input CSV does not exist: {candidate}")

    development = pd.read_csv(args.development_csv, dtype={"Patient_ID": "string"})
    report = {
        "purpose": "exact legacy-v2 schema and cohort-independence intake gate only",
        "model_version": "v2",
        "model_status": "research_only",
        "files": {"development": _file_record(args.development_csv)},
        "development": validate_legacy_v2_clinical_cohort(
            development, cohort_role="development"
        ),
        "external_cohort_structure_checked": False,
        "external_validation_metrics_calculated": False,
        "independent_clinical_validation_performed": False,
        "clinical_use_allowed": False,
    }

    if args.external_csv is not None:
        external = pd.read_csv(args.external_csv, dtype={"Patient_ID": "string"})
        report["files"]["external"] = _file_record(args.external_csv)
        report["external_cohort_structure_checked"] = True
        report["external_cohort_gate"] = validate_independent_v2_cohorts(
            development,
            external,
            identity_attestation_reference=args.identity_attestation_reference,
            identity_attestation_issuer=args.identity_attestation_issuer,
        )

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\\n",
        encoding="utf-8",
    )
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
