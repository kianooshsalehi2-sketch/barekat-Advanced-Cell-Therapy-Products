"""Unit tests for conservative ImmunoCAR Atlas field screening."""

from scripts.screen_immunocar_atlas import (
    classify_table,
    row_grain,
    source_v2_assessment,
    toxicity_assessment,
)


def test_sample_accession_alone_is_not_patient_level() -> None:
    grain, patient_field, unique_patients = row_grain(
        ["geo_accession", "cell_type"],
        [{"geo_accession": "GSM1", "cell_type": "T cell"}],
    )
    assert grain == "sample-level rows; patient linkage not demonstrated"
    assert patient_field is None
    assert unique_patients is None


def test_patient_id_and_cell_barcode_are_classified_as_single_cell_linkage() -> None:
    grain, patient_field, unique_patients = row_grain(
        ["patient_id", "cell_barcode", "cell_type"],
        [
            {"patient_id": "P1", "cell_barcode": "C1", "cell_type": "T cell"},
            {"patient_id": "P1", "cell_barcode": "C2", "cell_type": "T cell"},
            {"patient_id": "P2", "cell_barcode": "C3", "cell_type": "B cell"},
        ],
    )
    assert grain == "single-cell rows with patient linkage"
    assert patient_field == "patient_id"
    assert unique_patients == 2


def test_hla_context_accepts_multiple_field_examples() -> None:
    table = classify_table({
        "table_name": "hla_metadata.csv",
        "source_url": "https://example.invalid/hla_metadata.csv",
        "columns": ["patient_id", "HLA_genotype", "HLA_typing_method"],
        "rows": [
            {
                "patient_id": "P1",
                "HLA_genotype": "HLA-A*02:01",
                "HLA_typing_method": "high-resolution allele typing",
            },
            {
                "patient_id": "P2",
                "HLA_genotype": "HLA-DRB1*01:01",
                "HLA_typing_method": "high-resolution allele typing",
            },
        ],
    })
    assert table["hla"]["interpretation"] == "genotype/allele typing fields indicated"
    assert table["hla"]["fields"] == ["HLA_genotype", "HLA_typing_method"]


def test_crs_icans_fields_are_not_misclassified_as_response_fields() -> None:
    table = classify_table({
        "table_name": "clinical_metadata.csv",
        "source_url": "https://example.invalid/clinical_metadata.csv",
        "columns": [
            "patient_id",
            "best_response",
            "CRS_grade",
            "ICANS_grade",
            "CAR_product",
            "onset_day",
            "assay_method",
            "antigen_unit",
        ],
        "rows": [
            {
                "patient_id": "P1",
                "best_response": "CR",
                "CRS_grade": "2",
                "ICANS_grade": "0",
                "CAR_product": "axi-cel",
                "onset_day": "5",
                "assay_method": "flow cytometry",
                "antigen_unit": "percent positive",
            }
        ],
    })
    assert "best_response" in table["endpoints"]["response_fields"]
    assert "CRS_grade" not in table["endpoints"]["response_fields"]
    assert "CRS_grade" in table["endpoints"]["toxicity_fields"]
    assert "ICANS_grade" in table["endpoints"]["toxicity_fields"]
    assert "CRS_grade" in table["endpoints"]["grade_or_severity_fields"]
    assert table["car_product"]["value_examples"]["CAR_product"] == ["axi-cel"]


def test_fields_from_separate_tables_are_not_pooled_into_compatibility() -> None:
    feature_table = classify_table({
        "table_name": "patient_features.csv",
        "source_url": "https://example.invalid/patient_features.csv",
        "columns": ["patient_id", "CD19", "CD20", "assay_method", "antigen_unit"],
        "rows": [
            {
                "patient_id": "P1",
                "CD19": "12",
                "CD20": "10",
                "assay_method": "flow cytometry",
                "antigen_unit": "percent positive",
            }
        ],
    })
    outcome_table = classify_table({
        "table_name": "patient_outcomes.csv",
        "source_url": "https://example.invalid/patient_outcomes.csv",
        "columns": ["patient_id", "CAR_product", "best_response", "CRS_grade", "ICANS_grade", "onset_day"],
        "rows": [
            {
                "patient_id": "P1",
                "CAR_product": "axi-cel",
                "best_response": "CR",
                "CRS_grade": "2",
                "ICANS_grade": "0",
                "onset_day": "5",
            }
        ],
    })
    source = {
        "table_summaries": [feature_table, outcome_table],
    }
    v2 = source_v2_assessment(source)
    toxicity = toxicity_assessment(source)
    assert v2["all_required_fields_observed_together_in_one_patient_table"] is None
    assert v2["v2_status"] == "INCOMPLETE_ON_AVAILABLE_METADATA"
    assert toxicity["all_toxicity_fields_observed_together_in_one_patient_table"] is True

def test_baseline_timepoint_is_detected_separately_from_toxicity_onset() -> None:
    table = classify_table({
        "table_name": "patient_metadata.csv",
        "source_url": "https://example.invalid/patient_metadata.csv",
        "columns": ["patient_id", "baseline_visit", "CAR_product", "best_response"],
        "rows": [{
            "patient_id": "P1",
            "baseline_visit": "pre-infusion",
            "CAR_product": "axi-cel",
            "best_response": "CR",
        }],
    })
    assert table["endpoints"]["timepoint_fields"] == ["baseline_visit"]
    assert table["endpoints"]["timing_fields"] == []

def test_documentation_words_do_not_become_hla_or_response_endpoints() -> None:
    table = classify_table({
        "table_name": "help_table.csv",
        "source_url": "https://example.invalid/help_table.csv",
        "columns": ["Harmonisation Step", "Core Purpose", "This Module (Cross-Study)"],
        "rows": [{
            "Harmonisation Step": "Standardised Broad classification",
            "Core Purpose": "Descriptive trajectory",
            "This Module (Cross-Study)": "Response across studies",
        }],
    })
    assert table["hla"]["fields"] == []
    assert table["endpoints"]["response_fields"] == []

def test_sc_tcr_seq_is_not_misclassified_as_crs() -> None:
    table = classify_table({
        "table_name": "catalogue.csv",
        "source_url": "https://example.invalid/catalogue.csv",
        "columns": ["Dataset", "scTCR-seq"],
        "rows": [{"Dataset": "Study 1", "scTCR-seq": "Yes"}],
    })
    assert table["endpoints"]["toxicity_fields"] == []
