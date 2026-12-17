"""Tests for the research-only Haradhvala feature compatibility audit."""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from validate_haradhvala_external_baseline import (  # noqa: E402
    exact_shared_features,
    load_haradhvala,
)


def test_exact_shared_features_keep_training_order_and_exclude_alias():
    shared = exact_shared_features(
        ["A", "B", "pDCs", "C", "D"],
        ["D", "C", "pDC", "B", "A"],
    )
    assert shared == ["A", "B", "C", "D"]


def test_haradhvala_keeps_raw_response_codes_and_does_not_assign_semantics(tmp_path):
    path = tmp_path / "haradhvala.csv"
    pd.DataFrame(
        {
            "sample_id": [
                "Patient1-Baseline",
                "Patient2-Baseline",
                "Patient3-Baseline",
                "Patient4-Baseline",
            ],
            "Product": [0, 1, 0, 1],
            "A": [0.1, 0.2, 0.15, 0.25],
            "response": ["R", "R", "NR", "NR"],
        }
    ).to_csv(path, index=False)

    features, labels, metadata = load_haradhvala(path)

    assert labels.tolist() == ["R", "R", "NR", "NR"]
    assert metadata["response_semantics"].startswith("UNRESOLVED_SOURCE_CONFLICT")
    assert metadata["raw_response_code_counts"] == {"NR": 2, "R": 2}
    assert metadata["product_codebook_in_public_notebook"] == "GIL=0; NOV=1"
    assert list(features.columns) == ["A"]


def test_haradhvala_rejects_unknown_response_code(tmp_path):
    path = tmp_path / "haradhvala.csv"
    pd.DataFrame(
        {
            "sample_id": [
                "Patient1-Baseline",
                "Patient2-Baseline",
                "Patient3-Baseline",
                "Patient4-Baseline",
            ],
            "Product": [0, 1, 0, 1],
            "A": [0.1, 0.2, 0.15, 0.25],
            "response": ["Relapsed", "NR", "R", "NR"],
        }
    ).to_csv(path, index=False)

    with pytest.raises(ValueError, match="Unexpected or missing raw Haradhvala response labels"):
        load_haradhvala(path)


def test_haradhvala_rejects_non_baseline_or_duplicate_samples(tmp_path):
    path = tmp_path / "haradhvala.csv"
    pd.DataFrame(
        {
            "sample_id": ["Patient1-D7", "Patient1-D7"],
            "Product": [0, 1],
            "A": [0.1, 0.2],
            "response": ["R", "NR"],
        }
    ).to_csv(path, index=False)

    with pytest.raises(ValueError, match="sample_id must be present and unique"):
        load_haradhvala(path)


def test_haradhvala_rejects_invalid_product_code(tmp_path):
    path = tmp_path / "haradhvala.csv"
    pd.DataFrame(
        {
            "sample_id": [
                "Patient1-Baseline",
                "Patient2-Baseline",
                "Patient3-Baseline",
                "Patient4-Baseline",
            ],
            "Product": [0, 1, 2, 0],
            "A": [0.1, 0.2, 0.15, 0.25],
            "response": ["R", "R", "NR", "NR"],
        }
    ).to_csv(path, index=False)

    with pytest.raises(ValueError, match="Product codes must be 0/1"):
        load_haradhvala(path)
