"""Tests for synthetic data generation."""

from barekat_cell_therapy.data.synthetic import generate_cell_therapy_data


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
