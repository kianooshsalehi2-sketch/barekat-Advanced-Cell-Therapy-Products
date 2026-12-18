"""Offline tests for the separate GSE325315 cfRNA research workflow."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import joblib
import numpy as np
import pandas as pd


MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "validate_gse325315_cfrna_candidate.py"
SPEC = importlib.util.spec_from_file_location("cellforge_gse325315_candidate", MODULE_PATH)
assert SPEC is not None and SPEC.loader is not None
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_author_gene_set_parser_extracts_expected_distinct_feature_ids():
    source = """
LN:
  symbols: [A]
  ensembl: [ENSG00000000001.1, ENSG00000000002.1]
FMAC:
  symbols: [B]
  ensembl: [ENSG00000000003.1]
TEX:
  symbols: [C]
  ensembl: [ENSG00000000004.1]
"""
    sets = MODULE.parse_gene_sets(source)
    assert set(sets) == {"LN", "FMAC", "TEX"}
    assert sets["LN"] == ["ENSG00000000001.1", "ENSG00000000002.1"]
    assert len(sets["FMAC"]) == 1
    assert len(sets["TEX"]) == 1
    assert all(len(values) == len(set(values)) for values in sets.values())


def test_bootstrap_auc_interval_is_reproducible_and_ordered():
    y = np.array([0] * 10 + [1] * 10)
    probabilities = np.array(
        [0.05, 0.1, 0.2, 0.3, 0.4, 0.45, 0.48, 0.52, 0.55, 0.6,
         0.4, 0.5, 0.6, 0.7, 0.8, 0.85, 0.9, 0.92, 0.95, 0.99]
    )
    first = MODULE.bootstrap_auc(y, probabilities, seed=7, n=250)
    second = MODULE.bootstrap_auc(y, probabilities, seed=7, n=250)
    assert first == second
    assert len(first) == 2
    assert 0.0 <= first[0] <= first[1] <= 1.0


def test_holdout_evaluation_keeps_cohort_three_out_of_training_and_saves_research_model(tmp_path):
    rng = np.random.default_rng(42)
    genes = [f"ENSG_TEST_{i}" for i in range(8)]
    train_n, test_n = 40, 20
    y_train = np.array([0] * 20 + [1] * 20)
    y_test = np.array([0] * 10 + [1] * 10)
    train_features = rng.normal(size=(train_n, len(genes))) + y_train[:, None] * 0.35
    test_features = rng.normal(size=(test_n, len(genes))) + y_test[:, None] * 0.35
    ids_train = [f"TRAIN_{i:03d}" for i in range(train_n)]
    ids_test = [f"HOLDOUT_{i:03d}" for i in range(test_n)]
    expression = pd.DataFrame(
        np.vstack([train_features, test_features]),
        index=ids_train + ids_test,
        columns=genes,
    )
    metadata = pd.DataFrame({
        "sample_id": ids_train + ids_test,
        "cohort": ["Cohort 1"] * train_n + ["Cohort 3"] * test_n,
        "response": ["R" if value else "NR" for value in np.r_[y_train, y_test]],
    })
    artifact_path = tmp_path / "ln_model.joblib"
    result = MODULE.evaluate(
        expression, metadata, genes, ("Cohort 1",), model_artifact_path=artifact_path
    )
    assert result["train_cohorts"] == ["Cohort 1"]
    assert result["test_cohort"] == "Cohort 3"
    assert result["train_n"] == train_n
    assert result["test_n"] == test_n
    assert result["patient_overlap_count"] == 0
    assert result["test_used_for_tuning"] is False
    assert result["clinical_use_allowed"] is False
    assert result["treatment_decision_support_allowed"] is False
    assert 0.0 <= result["roc_auc"] <= 1.0
    assert artifact_path.exists() and artifact_path.stat().st_size > 0
    assert result["model_artifact"]["sha256"]
    bundle = joblib.load(artifact_path)
    assert bundle["feature_columns"] == genes
    assert bundle["training_cohorts"] == ["Cohort 1"]
    assert bundle["holdout_cohort_excluded_from_fit_and_tuning"] == "Cohort 3"
    assert bundle["governance"]["research_only"] is True
    assert bundle["governance"]["clinical_use_allowed"] is False
    assert bundle["governance"]["treatment_decision_support_allowed"] is False
    assert bundle["governance"]["cellforge_v2_validation"] is False
