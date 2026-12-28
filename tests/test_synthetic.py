"""Tests for synthetic data generation."""

import numpy as np

from barekat_cell_therapy.data.synthetic import (
    CAR_EFFICIENCY,
    generate_cell_therapy_data,
)


def test_generate_patients():
    df = generate_cell_therapy_data(n_patients=50, seed=1)
    assert len(df) == 50
    assert "Patient_ID" in df.columns
    assert "Treatment_Response" in df.columns
    assert "CRS_Grade" in df.columns
    assert df["Treatment_Response"].isin([0, 1]).all()
    assert set(df["CAR_Type"].unique()).issubset({"CARv1", "CARv2", "CARv3"})



def test_seeded_simulation_cohorts_have_disjoint_ids_and_synthetic_provenance():
    first = generate_cell_therapy_data(n_patients=40, seed=41)
    second = generate_cell_therapy_data(n_patients=40, seed=42)
    assert set(first["Patient_ID"]).isdisjoint(set(second["Patient_ID"]))
    assert first.attrs["data_provenance"] == "synthetic_simulator"
    assert second.attrs["data_provenance"] == "synthetic_simulator"


def test_synthetic_response_labels_have_no_generic_hla_bonus():
    frame = generate_cell_therapy_data(n_patients=500, seed=20261217)
    expected = []
    for _, row in frame.iterrows():
        target = row["Best_Target_Antigen"]
        base_probability = CAR_EFFICIENCY[row["CAR_Type"]] * row[f"{target}_Expression"] / 100
        expected.append(np.clip(base_probability, 0.1, 0.95))
    np.testing.assert_allclose(
        frame["Response_Probability"].to_numpy(),
        np.round(expected, 3),
        rtol=0,
        atol=0.0011,
    )
    assert all(f"HLA_{name}" in frame for name in [
        "A_0201", "DRB1_0101"
    ])
    assert frame.attrs["data_provenance"] == "synthetic_simulator"
