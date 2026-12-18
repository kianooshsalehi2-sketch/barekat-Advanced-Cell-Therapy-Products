from __future__ import annotations

from scripts.audit_atlas_geo_fallback import bounded_gzip_expand, parse_family_soft


def test_parse_family_soft_counts_samples_and_safe_field_groups() -> None:
    soft = """!Series_title = CAR-T test
^SAMPLE = GSM0001
!Sample_title = Patient 01 baseline PBMC
!Sample_geo_accession = GSM0001
!Sample_characteristics_ch1 = timepoint: baseline
!Sample_characteristics_ch1 = individual: Patient_01
!Sample_characteristics_ch1 = tissue: Peripheral Blood
!Sample_characteristics_ch1 = CRS grade: 1
!Sample_supplementary_file_1 = https://example.org/a.csv.gz
^SAMPLE = GSM0002
!Sample_title = Patient 02 post infusion
!Sample_geo_accession = GSM0002
!Sample_characteristics_ch1 = timepoint: post-infusion
!Sample_characteristics_ch1 = individual: Patient_02
!Sample_characteristics_ch1 = tissue: Bone Marrow
"""
    result = parse_family_soft(soft)
    assert result["sample_metadata_rows"] == 2
    assert result["unique_sample_accessions"] == 2
    assert result["field_groups"]["patient_reference_fields"] == ["individual"]
    assert result["field_groups"]["crs_icans_or_toxicity_fields"] == ["CRS grade"]
    assert result["field_groups"]["response_or_outcome_fields"] == []
    assert result["field_groups"]["timepoint_fields"] == ["timepoint"]
    assert result["sample_titles_with_patient_number_token"] == 2
    assert result["supplementary_file_references"] == 1
    assert "Patient_01" not in repr(result)
    assert result["non_sensitive_category_counts"]["timepoint"] == {
        "baseline": 1,
        "post-infusion": 1,
    }


def test_patient_ids_are_not_exposed_in_safe_category_counts() -> None:
    soft = """^SAMPLE = GSM0001
!Sample_characteristics_ch1 = patient in_sample: Healthy_3,Patient_01
!Sample_characteristics_ch1 = cell type: PBMC
"""
    result = parse_family_soft(soft)
    assert result["field_groups"]["patient_reference_fields"] == ["patient in_sample"]
    assert "Patient_01" not in repr(result)
    assert result["non_sensitive_category_counts"]["celltype"] == {"PBMC": 1}


def test_bounded_gzip_expand_round_trip() -> None:
    import gzip

    payload = gzip.compress(b"small metadata")
    assert bounded_gzip_expand(payload) == b"small metadata"
