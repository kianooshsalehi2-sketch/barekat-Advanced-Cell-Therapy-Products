from __future__ import annotations

import subprocess
import sys

import joblib
import numpy as np
from sklearn.feature_selection import VarianceThreshold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from scripts.train_gse325315_cfrna_baseline import build_signature_model

from barekat_cell_therapy.ml.preprocessing import (
    AdaptiveSelectKBest,
    ExpressionFilter,
    FixedFeatureSubset,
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

def test_fixed_feature_subset_preserves_order_and_rejects_invalid_contracts():
    values = np.arange(30, dtype=np.float64).reshape(6, 5)
    selector = FixedFeatureSubset([4, 1, 3]).fit(values)
    transformed = selector.transform(values)
    assert transformed.shape == (6, 3)
    np.testing.assert_array_equal(transformed, values[:, [4, 1, 3]])
    assert selector.get_support().tolist() == [False, True, False, True, True]

    with np.testing.assert_raises(ValueError):
        FixedFeatureSubset([1, 1]).fit(values)
    with np.testing.assert_raises(ValueError):
        FixedFeatureSubset([5]).fit(values)

def test_prespecified_signature_pipeline_normalizes_before_fixed_feature_selection(tmp_path):
    rng = np.random.default_rng(2027)
    labels = np.repeat([0, 1], 20)
    counts = rng.poisson(lam=100, size=(40, 60)).astype(np.int64)
    counts[labels == 1, :8] += 80

    model = build_signature_model(
        [2, 5, 9, 14], memory=joblib.Memory(location=tmp_path / "cache", verbose=0)
    )
    model.fit(counts, labels)
    transformed = model[:-1].transform(counts)

    assert list(model.named_steps) == [
        "tmm_log_cpm", "fixed_signature", "scaler", "classifier"
    ]
    assert transformed.shape == (40, 4)
    assert np.isfinite(transformed).all()
