from __future__ import annotations

import subprocess
import sys

import joblib
import numpy as np
from sklearn.feature_selection import VarianceThreshold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from barekat_cell_therapy.ml.preprocessing import (
    AdaptiveSelectKBest,
    ExpressionFilter,
    TMMLogCPM,
)


def test_custom_cf_rna_estimators_have_stable_import_paths_and_fitted_round_trip(tmp_path):
    rng = np.random.default_rng(2026)
    labels = np.repeat([0, 1], 20)
    counts = rng.poisson(lam=120, size=(40, 80)).astype(np.int64)
    counts[labels == 1, :10] += 100

    model = Pipeline(
        [
            ("normalization", TMMLogCPM()),
            ("expression_filter", ExpressionFilter(min_value=0.0, min_fraction=0.2)),
            ("variance", VarianceThreshold()),
            ("feature_selection", AdaptiveSelectKBest(k=12)),
            ("scaler", StandardScaler()),
        ]
    )
    model.fit(counts, labels)
    expected = model.transform(counts)
    assert expected.shape == (40, 12)
    assert np.isfinite(expected).all()
    assert {
        type(model.named_steps[name]).__module__
        for name in ("normalization", "expression_filter", "feature_selection")
    } == {"barekat_cell_therapy.ml.preprocessing"}

    artifact = tmp_path / "cf_rna_pipeline.joblib"
    joblib.dump({"model": model}, artifact)
    code = (
        "import joblib, numpy as np, sys; "
        "bundle = joblib.load(sys.argv[1]); "
        "model = bundle['model']; "
        "assert type(model.named_steps['normalization']).__module__ == "
        "'barekat_cell_therapy.ml.preprocessing'; "
        "assert type(model.named_steps['expression_filter']).__module__ == "
        "'barekat_cell_therapy.ml.preprocessing'; "
        "assert type(model.named_steps['feature_selection']).__module__ == "
        "'barekat_cell_therapy.ml.preprocessing'; "
        "x = np.load(sys.argv[2]); "
        "z = model.transform(x); "
        "assert z.shape == (40, 12) and np.isfinite(z).all()"
    )
    matrix_path = tmp_path / "counts.npy"
    np.save(matrix_path, counts)
    subprocess.run(
        [sys.executable, "-c", code, str(artifact), str(matrix_path)],
        check=True,
    )
