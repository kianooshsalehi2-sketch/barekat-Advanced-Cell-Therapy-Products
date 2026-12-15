from __future__ import annotations

import subprocess
import sys

import joblib
from sklearn.pipeline import Pipeline

from barekat_cell_therapy.ml.preprocessing import (
    AdaptiveSelectKBest,
    ExpressionFilter,
    TMMLogCPM,
)


def test_custom_cf_rna_estimators_have_stable_import_paths_and_round_trip(tmp_path):
    estimators = (TMMLogCPM(), ExpressionFilter(), AdaptiveSelectKBest())
    assert {type(item).__module__ for item in estimators} == {
        "barekat_cell_therapy.ml.preprocessing"
    }

    artifact = tmp_path / "cf_rna_pipeline.joblib"
    joblib.dump(
        {
            "model": Pipeline(
                [
                    ("normalization", estimators[0]),
                    ("expression_filter", estimators[1]),
                    ("feature_selector", estimators[2]),
                ]
            )
        },
        artifact,
    )
    code = (
        "import joblib, sys; "
        "bundle = joblib.load(sys.argv[1]); "
        "steps = bundle['model'].named_steps; "
        "assert type(steps['normalization']).__module__ == "
        "'barekat_cell_therapy.ml.preprocessing'; "
        "assert type(steps['expression_filter']).__module__ == "
        "'barekat_cell_therapy.ml.preprocessing'; "
        "assert type(steps['feature_selector']).__module__ == "
        "'barekat_cell_therapy.ml.preprocessing'"
    )
    subprocess.run([sys.executable, "-c", code, str(artifact)], check=True)
