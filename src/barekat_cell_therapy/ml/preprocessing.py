"""Stable, serializable preprocessing estimators for research cfRNA models."""

from __future__ import annotations

import numpy as np
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.feature_selection import SelectKBest, f_classif


class TMMLogCPM(BaseEstimator, TransformerMixin):
    """Training-fold-fitted TMM normalization followed by log2 CPM.

    The reference library is selected from the fit data only. Transforming a
    held-out cohort uses that frozen reference and does not refit on test data.
    """

    def __init__(self, prior_count: float = 0.5, min_common_features: int = 20):
        self.prior_count = prior_count
        self.min_common_features = min_common_features

    @staticmethod
    def _library_sizes(x: np.ndarray) -> np.ndarray:
        sizes = np.asarray(x, dtype=np.float64).sum(axis=1)
        if np.any(~np.isfinite(sizes)) or np.any(sizes <= 0):
            raise ValueError("Every sample must have a finite, positive library size.")
        return sizes

    @staticmethod
    def _tmm_factor(
        sample: np.ndarray,
        sample_size: float,
        reference: np.ndarray,
        reference_size: float,
        min_common_features: int,
    ) -> float:
        sample = np.asarray(sample, dtype=np.float64)
        reference = np.asarray(reference, dtype=np.float64)
        keep = (sample > 0) & (reference > 0)
        if int(keep.sum()) < min_common_features:
            return 1.0
        y = sample[keep]
        r = reference[keep]
        m = np.log2((y / sample_size) / (r / reference_size))
        a = 0.5 * np.log2((y / sample_size) * (r / reference_size))
        variance = ((sample_size - y) / (sample_size * y)) + (
            (reference_size - r) / (reference_size * r)
        )
        weights = np.divide(1.0, variance, out=np.zeros_like(variance), where=variance > 0)
        m_low, m_high = np.quantile(m, [0.30, 0.70])
        a_low, a_high = np.quantile(a, [0.05, 0.95])
        trimmed = (
            (m >= m_low)
            & (m <= m_high)
            & (a >= a_low)
            & (a <= a_high)
            & (weights > 0)
        )
        if int(trimmed.sum()) < min_common_features:
            return 1.0
        factor = float(2.0 ** np.average(m[trimmed], weights=weights[trimmed]))
        if not np.isfinite(factor) or factor <= 0:
            raise ValueError("TMM normalization produced an invalid factor.")
        return factor

    def fit(self, x: np.ndarray, y: np.ndarray | None = None) -> "TMMLogCPM":
        values = np.asarray(x, dtype=np.float64)
        if values.ndim != 2 or values.shape[0] < 2 or values.shape[1] < 2:
            raise ValueError("TMMLogCPM expects a 2D sample-by-feature count matrix.")
        if np.any(~np.isfinite(values)) or np.any(values < 0):
            raise ValueError("Counts must be finite and non-negative.")
        if np.any(np.abs(values - np.rint(values)) > 1e-8):
            raise ValueError("The source matrix must contain integer counts.")
        sizes = self._library_sizes(values)
        cpm = values / sizes[:, None] * 1_000_000.0
        upper_quartiles = np.nanquantile(
            np.where(cpm > 0, cpm, np.nan), 0.75, axis=1
        )
        upper_quartiles = np.nan_to_num(upper_quartiles, nan=0.0)
        target = float(np.mean(upper_quartiles))
        self.reference_index_ = int(np.argmin(np.abs(upper_quartiles - target)))
        self.reference_counts_ = values[self.reference_index_].copy()
        self.reference_library_size_ = float(sizes[self.reference_index_])
        self.n_features_in_ = int(values.shape[1])
        return self

    def transform(self, x: np.ndarray) -> np.ndarray:
        values = np.asarray(x, dtype=np.float64)
        if values.ndim != 2 or values.shape[1] != self.n_features_in_:
            raise ValueError("Transform matrix feature count does not match the fitted matrix.")
        if np.any(~np.isfinite(values)) or np.any(values < 0):
            raise ValueError("Counts must be finite and non-negative.")
        sizes = self._library_sizes(values)
        normalized = np.empty_like(values, dtype=np.float64)
        for index, (sample, size) in enumerate(zip(values, sizes, strict=True)):
            factor = self._tmm_factor(
                sample,
                float(size),
                self.reference_counts_,
                self.reference_library_size_,
                self.min_common_features,
            )
            effective_size = float(size) * factor
            normalized[index] = np.log2(
                ((sample + self.prior_count) / (effective_size + self.prior_count * 2.0))
                * 1_000_000.0
            )
        if np.any(~np.isfinite(normalized)):
            raise ValueError("TMM log-CPM transformation generated non-finite values.")
        return normalized


class ExpressionFilter(BaseEstimator, TransformerMixin):
    """Fold-contained expression filter used by the authors' LASSO analysis."""

    def __init__(self, min_value: float = 0.25, min_fraction: float = 0.25):
        self.min_value = min_value
        self.min_fraction = min_fraction

    def fit(self, x: np.ndarray, y: np.ndarray | None = None) -> "ExpressionFilter":
        values = np.asarray(x, dtype=np.float64)
        if values.ndim != 2 or values.shape[0] < 2 or values.shape[1] < 1:
            raise ValueError("ExpressionFilter expects a non-empty sample-by-feature matrix.")
        if np.any(~np.isfinite(values)):
            raise ValueError("Expression matrix contains non-finite values.")
        self.support_ = (
            (values > self.min_value).sum(axis=0)
            >= self.min_fraction * values.shape[0]
        )
        if not np.any(self.support_):
            raise ValueError("No features passed the training-fold expression filter.")
        self.n_features_in_ = int(values.shape[1])
        return self

    def transform(self, x: np.ndarray) -> np.ndarray:
        values = np.asarray(x, dtype=np.float64)
        if values.ndim != 2 or values.shape[1] != self.n_features_in_:
            raise ValueError("Expression matrix feature count differs from fitted data.")
        if np.any(~np.isfinite(values)):
            raise ValueError("Expression matrix contains non-finite values.")
        return values[:, self.support_]

    def get_support(self) -> np.ndarray:
        return self.support_.copy()


class AdaptiveSelectKBest(BaseEstimator, TransformerMixin):
    """Select at most k features after fold-specific variance filtering."""

    def __init__(self, k: int = 1000):
        self.k = k

    def fit(self, x: np.ndarray, y: np.ndarray) -> "AdaptiveSelectKBest":
        self.selector_ = SelectKBest(score_func=f_classif, k=min(self.k, x.shape[1]))
        self.selector_.fit(x, y)
        self.n_features_in_ = int(x.shape[1])
        return self

    def transform(self, x: np.ndarray) -> np.ndarray:
        if x.shape[1] != self.n_features_in_:
            raise ValueError("Feature count differs from the fitted selector.")
        return self.selector_.transform(x)

    def get_support(self) -> np.ndarray:
        return self.selector_.get_support()

class FixedFeatureSubset(BaseEstimator, TransformerMixin):
    """Select a prespecified, ordered feature subset after fold-local normalization."""

    def __init__(self, feature_indices: list[int]):
        self.feature_indices = feature_indices

    def fit(self, x: np.ndarray, y: np.ndarray | None = None) -> "FixedFeatureSubset":
        values = np.asarray(x)
        indices = np.asarray(self.feature_indices, dtype=np.int64)
        if values.ndim != 2 or values.shape[1] < 1:
            raise ValueError("FixedFeatureSubset expects a 2D feature matrix.")
        if indices.ndim != 1 or indices.size < 1:
            raise ValueError("At least one fixed feature index is required.")
        if np.any(indices < 0) or np.any(indices >= values.shape[1]):
            raise ValueError("Fixed feature index is outside the input feature range.")
        if len(np.unique(indices)) != len(indices):
            raise ValueError("Fixed feature indices must be unique.")
        self.feature_indices_ = indices.copy()
        self.n_features_in_ = int(values.shape[1])
        return self

    def transform(self, x: np.ndarray) -> np.ndarray:
        values = np.asarray(x)
        if values.ndim != 2 or values.shape[1] != self.n_features_in_:
            raise ValueError("Feature count differs from the fitted fixed-feature contract.")
        return values[:, self.feature_indices_]

    def get_support(self) -> np.ndarray:
        support = np.zeros(self.n_features_in_, dtype=bool)
        support[self.feature_indices_] = True
        return support

