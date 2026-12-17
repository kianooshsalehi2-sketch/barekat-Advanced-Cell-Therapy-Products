#!/usr/bin/env python3
"""Train CAR-T response model and emit auditable, hash-bound release evidence."""
import argparse
import hashlib
import json
import platform
from datetime import datetime, timezone
from pathlib import Path

import joblib
import pandas as pd
import sklearn
from barekat_cell_therapy.ml.trainer import train_response_model


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Train CAR-T response model and record version evidence")
    parser.add_argument("--input", type=str, default="data/raw/synthetic_patients.csv")
    parser.add_argument("--output-dir", type=str, default="data/models")
    parser.add_argument(
        "--data-provenance",
        choices=["synthetic_simulator", "real_research", "unknown"],
        default="unknown",
        help="Declared origin; unknown data can never qualify for production promotion",
    )
    args = parser.parse_args()
    dataset_path = Path(args.input)
    if not dataset_path.exists():
        raise SystemExit(f"Input not found: {dataset_path}. Run scripts/generate_data.py first.")

    dataset_bytes = dataset_path.read_bytes()
    frame = pd.read_csv(dataset_path)
    frame.attrs["data_provenance"] = args.data_provenance
    frame.attrs["source_file_sha256"] = hashlib.sha256(dataset_bytes).hexdigest()

    metrics = train_response_model(
        frame, output_dir=args.output_dir, data_provenance=args.data_provenance
    )
    out_dir = Path(args.output_dir)
    model_path = out_dir / "response_predictor_v2.pkl"
    if not model_path.exists():
        # Honor configured output filename when non-default settings are used.
        from barekat_cell_therapy.core.config import get_settings
        model_path = out_dir / get_settings().response_model
    model_sha = sha256_file(model_path)
    dataset_sha = hashlib.sha256(dataset_bytes).hexdigest()
    timestamp = datetime.now(timezone.utc).isoformat()
    model_bundle = joblib.load(model_path)
    estimator_parameters = model_bundle["model"].named_steps["logisticregression"].get_params(deep=False)
    regularization_parameter = (
        "alpha" if estimator_parameters.get("alpha") is not None else "C"
    )

    dataset_manifest = {
        "manifest_schema_version": "1.0",
        "dataset_id": dataset_path.name,
        "dataset_path": str(dataset_path),
        "dataset_sha256": dataset_sha,
        "dataset_bytes": len(dataset_bytes),
        "row_count": int(len(frame)),
        "column_count": int(len(frame.columns)),
        "columns": [str(column) for column in frame.columns],
        "declared_provenance": args.data_provenance,
        "generated_at_utc": timestamp,
        "source_file_hash_algorithm": "SHA-256",
        "data_audit": metrics.get("data_audit", {}),
        "split_audit": metrics.get("split_audit", {}),
        "note": "Hash identifies the exact input bytes used for this training run.",
    }
    write_json(out_dir / "dataset_manifest_v2.json", dataset_manifest)

    training_report = {
        "report_schema_version": "1.0",
        "model_version": "v2",
        "artifact_filename": model_path.name,
        "artifact_sha256": model_sha,
        "dataset_manifest": "dataset_manifest_v2.json",
        "dataset_sha256": dataset_sha,
        "training_timestamp_utc": timestamp,
        "algorithm": "standardized_logistic_regression",
        "estimator_parameters": {
            "pipeline_steps": ["StandardScaler", "LogisticRegression"],
            "logistic_regression": {
                regularization_parameter: estimator_parameters[regularization_parameter],
                "max_iter": estimator_parameters["max_iter"],
                "solver": estimator_parameters["solver"],
                "random_state": estimator_parameters["random_state"],
            },
            "holdout": {"strategy": "stratified_patient_level", "test_size": 0.25, "random_state": 42},
        },
        "runtime": {
            "python_version": platform.python_version(),
            "scikit_learn_version": sklearn.__version__,
            "pandas_version": pd.__version__,
        },
        "metrics": metrics,
        "validation_scope": metrics.get("validation_scope"),
        "independent_validation_passed": False,
        "production_eligible": False,
        "clinical_use_allowed": False,
        "treatment_decision_support_allowed": False,
        "research_only": True,
        "created_at_utc": timestamp,
        "limitations": [
            "This evidence records software training and holdout evaluation only.",
            "Synthetic simulator data do not establish biological or clinical validity.",
            "Independent feature-compatible cohort validation and clinical approval are not established.",
        ],
    }
    write_json(out_dir / "training_validation_report_v2.json", training_report)

    registry_path = out_dir / "registry.json"
    if registry_path.exists():
        registry = json.loads(registry_path.read_text(encoding="utf-8"))
        for item in registry.get("versions", []):
            if item.get("version") == "v2":
                item["artifact_sha256"] = model_sha
                item["dataset_manifest"] = "dataset_manifest_v2.json"
                item["training_validation_report"] = "training_validation_report_v2.json"
                item["estimator_parameters"] = training_report["estimator_parameters"]
                item["runtime"] = training_report["runtime"]
                item["metrics"]["dataset_sha256"] = dataset_sha
                item["metrics"]["artifact_sha256"] = model_sha
                item["metrics"]["research_only"] = True
                item["metrics"]["production_eligible"] = False
                item["metrics"]["clinical_use_allowed"] = False
                item["metrics"]["treatment_decision_support_allowed"] = False
        write_json(registry_path, registry)

    print("Training and version evidence complete:")
    print("  model_version: v2")
    print(f"  model_sha256: {model_sha}")
    print(f"  dataset_sha256: {dataset_sha}")
    print(f"  dataset_manifest: {out_dir / 'dataset_manifest_v2.json'}")
    print(f"  training_validation_report: {out_dir / 'training_validation_report_v2.json'}")
    for key, value in metrics.items():
        print(f"  {key}: {value}")


if __name__ == "__main__":
    main()
