from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from train_gse325315_cfrna_baseline import (  # noqa: E402
    TMMLogCPM,
    build_model,
    build_patient_manifest,
    evaluate_holdout,
    load_count_matrix,
)


def _write_csv(path: Path, header: list[str], rows: list[list[str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


def _sample_rows() -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    pairs = [
        ("S001", "GSM001", "Cohort 1", "R"),
        ("S002", "GSM002", "Cohort 1", "NR"),
        ("S003", "GSM003", "Cohort 2", "R"),
        ("S004", "GSM004", "Cohort 3", "NR"),
    ]
    mapping, metadata = [], []
    for patient, gsm, cohort, response in pairs:
        title = f"Plasma cfRNA for subject: {patient}"
        description = f"Library name: {patient}"
        mapping.append({
            "matrix_sample_id": patient,
            "geo_accession": gsm,
            "cohort_annotation": f"batch: {cohort}",
            "response_annotation": f"response: {response}",
            "sample_title": title,
            "sample_description": description,
        })
        metadata.append({
            "geo_accession": gsm,
            "!Sample_geo_accession": gsm,
            "!Sample_title": title,
            "!Sample_description": description,
        })
    return mapping, metadata


def test_patient_manifest_reconciles_subject_library_and_geo(tmp_path: Path) -> None:
    mapping, metadata = _sample_rows()
    mapping_path = tmp_path / "mapping.csv"
    metadata_path = tmp_path / "metadata.csv"
    _write_csv(mapping_path, list(mapping[0]), [list(row.values()) for row in mapping])
    _write_csv(metadata_path, list(metadata[0]), [list(row.values()) for row in metadata])

    manifest, report = build_patient_manifest(
        mapping_path, metadata_path, strict_study_design=False
    )

    assert len(manifest) == 4
    assert len({row["patient_id"] for row in manifest}) == 4
    assert report["one_library_per_subject"] is True
    assert report["one_GSM_per_subject"] is True
    assert report["cohort_counts"] == {"Cohort 1": 2, "Cohort 2": 1, "Cohort 3": 1}
    assert manifest[0]["sample_timepoint"] == "near_leukapheresis"
    assert manifest[2]["sample_timepoint"] == "before_lymphodepletion"
    assert "not_determinable" in manifest[0]["censoring_status"]


def test_patient_manifest_rejects_duplicate_subject(tmp_path: Path) -> None:
    mapping, metadata = _sample_rows()
    mapping[1]["sample_title"] = mapping[0]["sample_title"]
    mapping_path = tmp_path / "mapping.csv"
    metadata_path = tmp_path / "metadata.csv"
    _write_csv(mapping_path, list(mapping[0]), [list(row.values()) for row in mapping])
    _write_csv(metadata_path, list(metadata[0]), [list(row.values()) for row in metadata])

    with pytest.raises(ValueError, match="identity mismatch|Duplicate"):
        build_patient_manifest(mapping_path, metadata_path, strict_study_design=False)


def test_count_matrix_requires_exact_mapping(tmp_path: Path) -> None:
    matrix_path = tmp_path / "counts.csv"
    pd.DataFrame({
        "gene_id": ["g1", "g2"],
        "S001": [10, 0],
        "S002": [2, 8],
    }).to_csv(matrix_path, index=False)
    values, sample_ids, features = load_count_matrix(matrix_path, {"S001", "S002"})
    assert values.shape == (2, 2)
    assert set(sample_ids) == {"S001", "S002"}
    assert features == ["g1", "g2"]
    with pytest.raises(ValueError, match="exactly match"):
        load_count_matrix(matrix_path, {"S001", "S003"})


def test_tmm_log_cpm_fit_transform_is_finite_and_fold_local() -> None:
    rng = np.random.default_rng(42)
    train = rng.poisson(lam=20, size=(8, 40)).astype(float)
    test = rng.poisson(lam=25, size=(3, 40)).astype(float)
    transformer = TMMLogCPM(min_common_features=5).fit(train)
    transformed = transformer.transform(test)
    assert transformed.shape == test.shape
    assert np.isfinite(transformed).all()
    assert transformer.reference_counts_.shape == (40,)


def test_model_feature_selection_is_inside_pipeline() -> None:
    model = build_model(12)
    names = [name for name, _ in model.steps]
    assert names == [
        "tmm_log_cpm",
        "expression_filter",
        "variance",
        "feature_selection",
        "scaler",
        "classifier",
    ]
    assert model.named_steps["classifier"].penalty == "l1"
    assert model.named_steps["classifier"].solver == "liblinear"


def test_cohort3_is_evaluated_once_after_discovery_model_selection() -> None:
    rng = np.random.default_rng(2026)
    manifest = []
    sample_ids = []
    for cohort, n in [("Cohort 1", 28), ("Cohort 2", 28), ("Cohort 3", 35)]:
        for index in range(n):
            patient = f"{cohort.replace(' ', '')}_{index:02d}"
            r_count = 17 if cohort == "Cohort 1" else 22 if cohort == "Cohort 2" else 25
            response = "R" if index < r_count else "NR"
            manifest.append({
                "patient_id": patient,
                "matrix_sample_id": patient,
                "cohort": cohort,
                "response_label": response,
            })
            sample_ids.append(patient)
    signature_payload = json.loads(
        (
            ROOT
            / "data"
            / "real"
            / "GSE325315"
            / "GSE325315_prespecified_signatures.json"
        ).read_text(encoding="utf-8")
    )
    signature_features = list(
        dict.fromkeys(
            feature
            for definition in signature_payload["signatures"].values()
            for feature in definition["ensembl_ids"]
        )
    )
    features = signature_features + [f"synthetic_gene_{i}" for i in range(40)]
    matrix = rng.poisson(lam=20, size=(91, len(features))).astype(float)
    report, _ = evaluate_holdout(
        matrix,
        sample_ids,
        features,
        manifest,
        bootstrap_iterations=100,
    )
    assert report["data_split"]["discovery_n"] == 56
    assert report["data_split"]["holdout_n"] == 35
    assert report["data_split"]["patient_overlap"] == 0
    assert report["data_split"]["multi_site_external_validation"] is False
    assert report["clinical_use"] is False
    assert set(report["prespecified_signature_analysis"]["signatures"]) == {
        "LN",
        "FMAC",
        "TEX",
    }
    assert report["prespecified_signature_analysis"]["clinical_use"] is False
    assert any(
        "91/91 sample coverage" in item
        for item in report["methodological_limits"]
    )
    assert not any(
        "author matrix failed" in item.lower()
        for item in report["methodological_limits"]
    )
