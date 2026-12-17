"""Tests for the isolated real-cohort baseline modeling workflow."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from scripts.train_real_cohort_models import load_cohort, train_one_cohort


def make_sc_fixture(root):
    matrix_dir = root / "GSE267097"
    matrix_dir.mkdir(parents=True, exist_ok=True)
    split_specs = [
        ("train", 18, 12),
        ("internal_validation", 6, 4),
        ("held_out_test", 6, 4),
    ]
    rng = np.random.default_rng(42)
    manifests = []
    columns = {}
    sample_no = 0
    for split_name, count, responders in split_specs:
        for local_index in range(count):
            patient_id = f"P{sample_no:02d}"
            response = "R" if local_index < responders else "NR"
            label = 1 if response == "R" else 0
            values = rng.normal(0.0, 0.4, size=12)
            values[0] += 2.0 * label
            values[1] += 0.5 * label
            columns[patient_id] = values
            manifests.append(
                {
                    "patient_id_pseudonym": patient_id,
                    "response_label": response,
                    "split": split_name,
                    "source_dataset": "GSE267097",
                    "product": "GIL" if sample_no % 2 else "NOV",
                    "car_costimulation": "CD28" if sample_no % 2 else "41BB",
                    "cell_count": "100",
                }
            )
            sample_no += 1
    matrix = pd.DataFrame(columns)
    matrix.insert(0, "gene_name", [f"Gene{i}" for i in range(12)])
    matrix.insert(0, "gene_id", [f"ENSG{i:05d}" for i in range(12)])
    matrix.to_csv(
        matrix_dir / "patient_pseudobulk_log1p_cpm.csv.gz",
        index=False,
        compression="gzip",
    )
    # Reverse manifest order to prove loading uses identifier alignment, not row position.
    pd.DataFrame(manifests[::-1]).to_csv(matrix_dir / "patient_split_manifest.csv", index=False)
    return matrix_dir


def test_load_cohort_aligns_expression_and_manifest_by_patient_id(tmp_path):
    make_sc_fixture(tmp_path)
    expression, manifest, features = load_cohort(tmp_path, "GSE267097")
    assert expression.shape == (30, 12)
    assert len(features) == 12
    assert list(expression.index) == manifest["patient_id_pseudonym"].tolist()
    assert set(manifest["split"]) == {"train", "internal_validation", "held_out_test"}


def test_load_cohort_rejects_matrix_manifest_mismatch(tmp_path):
    matrix_dir = make_sc_fixture(tmp_path)
    manifest_path = matrix_dir / "patient_split_manifest.csv"
    manifest = pd.read_csv(manifest_path)
    manifest.loc[0, "patient_id_pseudonym"] = "MISSING_PATIENT"
    manifest.to_csv(manifest_path, index=False)
    with pytest.raises(ValueError, match="identifiers differ"):
        load_cohort(tmp_path, "GSE267097")


def test_train_one_cohort_writes_candidate_without_production_promotion(tmp_path):
    make_sc_fixture(tmp_path / "input")
    result = train_one_cohort(tmp_path / "input", tmp_path / "output", "GSE267097")
    cohort_dir = tmp_path / "output" / "GSE267097"
    assert result["status"] == "COMPLETED_EXPLORATORY"
    assert result["patient_count"] == 30
    assert result["production_promotion"] == "PROHIBITED_BY_THIS_EXPERIMENT"
    assert result["evaluations"]["held_out_test"]["n_patients"] == 6
    assert (cohort_dir / "candidate_model.joblib").is_file()
    assert (cohort_dir / "evaluation.json").is_file()
