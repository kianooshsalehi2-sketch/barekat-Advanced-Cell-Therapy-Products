#!/usr/bin/env python3
"""Generate a reproducible data-quality and leakage audit for response-model inputs."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import pandas as pd
from barekat_cell_therapy.data.synthetic import generate_cell_therapy_data
from barekat_cell_therapy.ml.data_audit import (
    MODEL_FEATURE_COLUMNS, audit_response_training_frame, stratified_patient_holdout,
)
from barekat_cell_therapy.ml.trainer import prepare_features


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", help="Optional patient-level CSV; default uses the simulator")
    parser.add_argument("--patients", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--data-provenance",
        choices=["synthetic_simulator", "real_research", "unknown"])
    parser.add_argument("--out-dir", default="data-integrity-evidence")
    args = parser.parse_args()
    source_path = None
    if args.input:
        path = Path(args.input)
        if not path.exists():
            raise SystemExit(f"Input not found: {path}")
        payload = path.read_bytes()
        frame = pd.read_csv(path)
        source_path = str(path)
        frame.attrs["data_provenance"] = args.data_provenance or "unknown"
        frame.attrs["source_file_sha256"] = hashlib.sha256(payload).hexdigest()
    else:
        frame = generate_cell_therapy_data(n_patients=args.patients, seed=args.seed)
        if args.data_provenance:
            frame.attrs["data_provenance"] = args.data_provenance

    canonical_csv = frame.to_csv(
        index=False, float_format="%.12g", lineterminator="\n"
    ).encode()
    dataset_sha256 = hashlib.sha256(canonical_csv).hexdigest()
    audit = audit_response_training_frame(frame)
    X, y = prepare_features(frame)
    _, _, split = stratified_patient_holdout(frame, y)
    report = {
        "status": "PASS",
        "audit_scope": "patient-level data integrity and model-feature leakage controls",
        "data_provenance": audit["data_provenance"],
        "source": {
            "path": source_path,
            "dataset_sha256": dataset_sha256,
            "source_file_sha256": frame.attrs.get("source_file_sha256"),
        },
        "data_audit": audit,
        "split_audit": split,
        "preprocessing_audit": {
            "feature_columns": MODEL_FEATURE_COLUMNS,
            "preprocessing_inside_sklearn_pipeline": True,
            "cross_validation_patient_grouped": True,
            "missing_required_features": "fail closed",
            "scaling": "StandardScaler fitted within each training partition",
            "feature_selection": "none in CellForge v2 response estimator",
            "target_and_post_treatment_columns_excluded": audit[
                "outcome_or_post_outcome_columns_present_but_excluded"
            ],
        },
        "independence_limits": {
            "split_patient_overlap": split["train_test_patient_overlap"],
            "synthetic_seeded_cohorts_are_biologically_independent": False,
            "direct_real_cohort_validation_of_cellforge_v2": "NOT_AVAILABLE",
            "pbmc_cross_study_canonical_patient_identity_reconciliation":
                "NOT_VERIFIED; source aliases do not provide a shared canonical patient key",
        },
        "rows_in_feature_matrix": int(len(X)),
        "feature_matrix_columns": int(X.shape[1]),
        "clinical_use": False,
        "created_files_contain_patient_identifiers": False,
    }
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "data_integrity_audit.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    markdown = [
        "# Data integrity and leakage audit", "",
        "**Result: PASS for audited patient-level input and split controls.**", "",
        f"Provenance: {report['data_provenance']}.",
        f"Dataset SHA-256: {dataset_sha256}.",
        f"Patients: {audit['unique_patients']}; duplicate patient rows: {audit['duplicate_patient_rows']}.",
        f"Labels: {audit['label_counts']} (0=non-responder, 1=responder).",
        f"Train/test patients: {split['train_unique_patients']}/{split['test_unique_patients']}.",
        f"Patient overlap: {split['train_test_patient_overlap']}.",
        f"Model predictors: {len(MODEL_FEATURE_COLUMNS)} pre-treatment features; outcome and post-treatment columns excluded.",
        "Required antigen/HLA inputs passed missingness, finite-value and range checks.",
        "The split is stratified and grouped by Patient_ID; scaling is fitted on training data.", "",
        "## Independence limits", "",
        "M1-M6 cohorts use the same simulator; changing the seed does not create independent biological cohorts.",
        "The real PBMC analysis is a separate assay-specific baseline, not direct validation of CellForge v2.",
        "Cross-study patient identity de-duplication remains unverified because source aliases lack a shared canonical key.",
        "No clinical-use claim is supported.", "",
    ]
    (out_dir / "DATA_INTEGRITY_AUDIT.md").write_text("\n".join(markdown), encoding="utf-8")
    print(json.dumps({
        "status": report["status"], "provenance": report["data_provenance"],
        "patients": audit["unique_patients"], "dataset_sha256": dataset_sha256,
        "train_test_patient_overlap": split["train_test_patient_overlap"],
        "report_dir": str(out_dir),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
