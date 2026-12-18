from __future__ import annotations

import json

import pytest


def test_patient_level_h5ad_qc_uses_obs_only_and_redacts_patient_ids(tmp_path) -> None:
    h5py = pytest.importorskip("h5py")
    import numpy as np

    from scripts.qc_zenodo_patient_h5ad import summarize_h5ad

    h5ad_path = tmp_path / "synthetic_patient_atlas.h5ad"
    rows = {
        "Norm_Patient_Name": ["PAT-ALPHA", "PAT-ALPHA", "PAT-BETA", "PAT-GAMMA"],
        "Time_Point_Ranges": ["Infusion_Product"] * 4,
        "STATUS": ["DISEASE"] * 4,
        "Antigen": ["Blood"] * 4,
        "Stimulated": ["NO"] * 4,
        "Max_Response": ["CR", "CR", "NR", "NR"],
        "Age_Range": ["40-60", "40-60", ">60", "40-60"],
        "Sex": ["F", "F", "M", "M"],
        "orig_ident": ["Study-A", "Study-A", "Study-A", "Study-B"],
        "Product_norm": ["IP-1", "IP-1", "IP-2", "IP-3"],
        "ICANS_Grade_Range": ["0", "0", "1-2", "0"],
        "CRS_Grade_Range": ["0", "0", "1-2", "0"],
        "manual_celltype_annotation_high": [
            "Monocyte-like T cells", "Other", "Other", "Other"
        ],
    }
    with h5py.File(h5ad_path, "w") as atlas:
        obs = atlas.create_group("obs")
        for field, values in rows.items():
            obs.create_dataset(field, data=np.asarray(values, dtype="S"))
        # A matrix exists in the H5AD fixture; the QC function must not access it.
        atlas.create_dataset("X", data=np.zeros((4, 3), dtype="float32"))

    qc = summarize_h5ad(h5ad_path)

    assert qc["status"] == "PASS"
    assert qc["data_grain"]["h5ad_obs_rows"] == 4
    assert qc["data_grain"]["base_filter_cell_rows"] == 4
    assert qc["data_grain"]["base_filter_unique_patients"] == 3
    assert qc["base_patient_metadata_qc"]["consistency_conflict_patients"] == 0
    assert qc["base_patient_metadata_qc"]["IAC_presence_patients"] == 1
    assert qc["composition_source_filter"]["composition_filtered_cell_rows"] == 4
    assert qc["composition_source_filter"]["valid_patient_metadata_count"] == 3
    assert qc["composition_source_filter"]["model_eligible_studies"] == ["Study-A"]
    assert qc["composition_source_filter"]["expected_source_analysis_reproduction"][
        "model_patients"
    ]["observed"] == 2
    assert qc["composition_source_filter"]["expected_source_analysis_reproduction"][
        "model_infusion_products"
    ]["observed"] == 2
    assert qc["composition_source_filter"]["expected_source_analysis_reproduction"][
        "model_cells"
    ]["observed"] == 3
    serialized = json.dumps(qc, sort_keys=True)
    for patient_id in ("PAT-ALPHA", "PAT-BETA", "PAT-GAMMA"):
        assert patient_id not in serialized
    assert qc["disclosure"]["patient_identifiers_written"] is False
    assert qc["disclosure"]["expression_matrix_X_read"] is False
