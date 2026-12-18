"""Unit tests for conservative ImmunoCAR Atlas field screening."""

from scripts.screen_immunocar_atlas import (
    aggregate_patient_table_from_samples,
    classify_table,
    discover_immunocar_detail_candidates,
    row_grain,
    screen_immunocar_dataset_pages,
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


def test_patient_id_plus_sample_id_is_sample_level_not_patient_level() -> None:
    grain, patient_field, unique_patients = row_grain(
        ["Patient ID", "Sample ID", "Timepoint", "Therapy"],
        [
            {"Patient ID": "P1", "Sample ID": "S1", "Timepoint": "pre-treatment", "Therapy": "Axi-cel"},
            {"Patient ID": "P1", "Sample ID": "S2", "Timepoint": "post-treatment", "Therapy": "Axi-cel"},
        ],
    )
    assert grain == "sample-level rows with patient linkage"
    assert patient_field == "Patient ID"
    assert unique_patients == 1


def test_patient_aggregation_keeps_only_within_patient_stable_fields() -> None:
    table = {
        "table_name": "study_clinical_features.csv",
        "source_url": "https://example.invalid/study_clinical_features.csv",
        "columns": [
            "Patient ID", "Sample ID", "Timepoint", "Therapy",
            "CAR Type", "Broad Response", "Age",
        ],
        "rows": [
            {
                "Patient ID": "private-patient-A", "Sample ID": "S1",
                "Timepoint": "pre-treatment", "Therapy": "Axi-cel",
                "CAR Type": "CD19", "Broad Response": "R", "Age": "61",
            },
            {
                "Patient ID": "private-patient-A", "Sample ID": "S2",
                "Timepoint": "post-treatment", "Therapy": "Axi-cel",
                "CAR Type": "CD19", "Broad Response": "R", "Age": "61",
            },
            {
                "Patient ID": "private-patient-B", "Sample ID": "S3",
                "Timepoint": "pre-treatment", "Therapy": "Tisa-cel",
                "CAR Type": "CD19", "Broad Response": "NR", "Age": "70",
            },
        ],
    }
    classified = classify_table(table)
    assert classified["row_grain"] == "sample-level rows with patient linkage"
    aggregate = aggregate_patient_table_from_samples({**table, **classified})
    assert aggregate is not None
    assert len(aggregate["rows"]) == 1
    assert aggregate["columns"][0] == "Patient ID"
    assert aggregate["rows"][0]["Patient ID"] == "SCREEN_PATIENT_00000001"
    assert aggregate["patient_level_field_coverage"]["Timepoint"]["patients_with_conflicting_values"] == 0
    assert aggregate["patient_level_field_coverage"]["Therapy"]["patients_with_one_consistent_value"] == 1
    assert aggregate["patient_sample_selection"]["source_patient_count"] == 2
    assert aggregate["patient_sample_selection"]["retained_patient_count"] == 1
    assert aggregate["patient_sample_selection"]["patients_with_multiple_samples"] == 1
    assert aggregate["patient_sample_selection"]["patients_excluded_for_sample_ambiguity"] == 1
    assert aggregate["patient_sample_selection"]["prespecified_sample_selection_rule_documented"] is False
    assert "private-patient-A" not in str(aggregate)
    patient_summary = classify_table(aggregate)
    assert patient_summary["row_grain"].startswith("patient-level rows")


def test_dataset_detail_candidates_use_product_suffix_only_for_duplicate_studies() -> None:
    catalogue = {
        "columns": ["Dataset", "Analysis", "CAR-T Therapy"],
        "rows": [
            {"Dataset": "GSE197268", "Analysis": "", "CAR-T Therapy": "Tisa-cel Therapy"},
            {"Dataset": "GSE197268", "Analysis": "", "CAR-T Therapy": "Axi-cel Therapy"},
            {"Dataset": "GSE217245", "Analysis": "", "CAR-T Therapy": "Clinical Trial"},
        ],
    }
    candidates = discover_immunocar_detail_candidates([catalogue])
    slugs = {item["slug"] for item in candidates}
    assert slugs == {"GSE197268_Axi-cel", "GSE197268_Tisa-cel", "GSE217245"}
    assert all(
        item["detail_url"] == f"https://car-t-atlas.igib.res.in/dataset/{item['slug']}"
        for item in candidates
    )
    assert all(item["clinical_table_selector"] == "#clinical-table" for item in candidates)


def test_immunocar_metadata_screen_parses_bounded_server_rendered_clinical_html(monkeypatch) -> None:
    import hashlib

    from scripts import screen_immunocar_atlas as screening

    html_payload = b"""
    <html><body>
      <table id="summary"><thead><tr><th>Dataset</th><th>Patients</th></tr></thead>
        <tbody><tr><td>GSE197268</td><td>13</td></tr></tbody>
      </table>
      <table id="clinical-table"><thead><tr>
        <th>Patient ID</th><th>Sample ID</th><th>Timepoint</th><th>Therapy</th>
        <th>Broad Response</th><th>Granular Response</th>
      </tr></thead><tbody>
        <tr><td>P1</td><td>S1</td><td>pre-treatment</td><td>Axi-cel</td><td>R</td><td>CR</td></tr>
        <tr><td>P1</td><td>S2</td><td>post-treatment</td><td>Axi-cel</td><td>R</td><td>CR</td></tr>
        <tr><td>P2</td><td>S3</td><td>pre-treatment</td><td>Axi-cel</td><td>NR</td><td>PD</td></tr>
      </tbody></table>
    </body></html>
    """
    calls = []

    def fake_request(url: str, max_bytes: int):
        calls.append((url, max_bytes))
        return html_payload, {
            "requested_url": url,
            "final_url": url,
            "http_status": 200,
            "content_type": "text/html; charset=utf-8",
            "content_length_header": str(len(html_payload)),
            "downloaded_bytes": len(html_payload),
            "sha256": hashlib.sha256(html_payload).hexdigest(),
            "elapsed_seconds": 0.001,
        }

    monkeypatch.setattr(screening, "request_bytes", fake_request)
    source = {
        "tables": [{
            "table_name": "browse_by_study",
            "source_url": "https://car-t-atlas.igib.res.in/browse/by_study",
            "columns": ["Dataset", "CAR-T Therapy"],
            "rows": [{"Dataset": "GSE197268", "CAR-T Therapy": "Axi-cel Therapy"}],
        }],
        "metadata_downloads": [],
        "errors": [],
    }

    screen_immunocar_dataset_pages(source)

    assert len(calls) == 1
    assert calls[0][0] == "https://car-t-atlas.igib.res.in/dataset/GSE197268"
    assert calls[0][1] <= screening.MAX_PAGE_BYTES
    assert source["metadata_downloads"][0]["download_type"] == "per-study clinical-features HTML"
    assert source["immunocar_clinical_metadata_download_bytes"] == len(html_payload)
    sample_table = next(
        item for item in source["tables"]
        if item.get("table_kind", "").startswith("downloaded per-study")
    )
    assert sample_table["table_id"] == "clinical-table"
    sample_classification = classify_table(sample_table)
    assert sample_classification["row_count"] == 3
    assert sample_classification["row_grain"] == "sample-level rows with patient linkage"
    patient_aggregate = next(
        item for item in source["tables"]
        if item.get("table_kind", "").startswith("de-identified patient-level")
    )
    assert len(patient_aggregate["rows"]) == 1
    assert patient_aggregate["patient_sample_selection"]["patients_with_multiple_samples"] == 1
    assert patient_aggregate["patient_sample_selection"]["retained_patient_count"] == 1
    assert "P1" not in str(patient_aggregate["rows"])

 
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


def test_relapse_phenotype_is_qualitative_not_quantitative_antigen_measurement() -> None:
    table = classify_table({
        "table_name": "study_clinical_features.csv",
        "source_url": "https://example.invalid/study_clinical_features.csv",
        "columns": [
            "Patient ID", "Sample ID", "Relapse Phenotype",
            "Relapse Assessment", "CAR Type",
        ],
        "rows": [
            {
                "Patient ID": "P1", "Sample ID": "S1",
                "Relapse Phenotype": "CD19 +ve", "Relapse Assessment": "IHC",
                "CAR Type": "CD19",
            },
            {
                "Patient ID": "P2", "Sample ID": "S2",
                "Relapse Phenotype": "CD19 weak/patchy", "Relapse Assessment": "IHC",
                "CAR Type": "CD19",
            },
        ],
    })
    assert table["antigen_measurements"] == []
    qualitative = table["qualitative_tumor_antigen_assessment"]
    assert qualitative["fields"] == ["Relapse Phenotype"]
    assert qualitative["assessment_method_or_context_fields"] == ["Relapse Assessment"]
    assert {item["antigen"] for item in qualitative["antigen_labels_observed_in_qualitative_fields"]} == {"CD19"}
    assert "not direct quantitative" in qualitative["interpretation"]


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


def test_generic_toxicity_field_is_not_relabelled_as_crs_or_icans() -> None:
    table = classify_table({
        "table_name": "clinical_features.csv",
        "source_url": "https://example.invalid/clinical_features.csv",
        "columns": ["Patient ID", "Sample ID", "Therapy", "Toxicity"],
        "rows": [
            {
                "Patient ID": "P1",
                "Sample ID": "S1",
                "Therapy": "axi-cel",
                "Toxicity": "No",
            },
            {
                "Patient ID": "P2",
                "Sample ID": "S2",
                "Therapy": "axi-cel",
                "Toxicity": "Yes",
            },
        ],
    })
    assert table["endpoints"]["toxicity_fields"] == []
    assert table["endpoints"]["generic_unclassified_toxicity_fields"] == ["Toxicity"]
    assert table["endpoints"]["generic_unclassified_toxicity_value_examples"]["Toxicity"] == ["No", "Yes"]

    toxicity = toxicity_assessment({"table_summaries": [table]})
    assert toxicity["observed_generic_unclassified_toxicity_fields"] == ["Toxicity"]
    assert toxicity["observed_toxicity_fields"] == []
    assert toxicity["conditions"]["CRS_endpoint_field"] is False
    assert toxicity["conditions"]["ICANS_endpoint_field"] is False
    assert toxicity["field_level_screening"] == "INSUFFICIENT_FIELDS_IN_SCREENED_METADATA"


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
        "columns": ["patient_id", "CAR_product", "best_response", "CRS_grade", "ICANS_grade", "CRS_onset_day"],
        "rows": [
            {
                "patient_id": "P1",
                "CAR_product": "axi-cel",
                "best_response": "CR",
                "CRS_grade": "2",
                "ICANS_grade": "0",
                "CRS_onset_day": "5",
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

def test_response_months_are_not_response_assessment_day_or_date() -> None:
    table = classify_table({
        "table_name": "clinical_features.html",
        "source_url": "https://example.invalid/clinical_features.html",
        "columns": [
            "Patient ID", "Sample ID", "Broad Response",
            "Broad ResponseTime (M)", "Granular ResponseTime (M)",
        ],
        "rows": [{
            "Patient ID": "P1",
            "Sample ID": "S1",
            "Broad Response": "R",
            "Broad ResponseTime (M)": "6",
            "Granular ResponseTime (M)": "6",
        }],
    })
    assert table["endpoints"]["response_assessment_time_fields"] == []


def test_explicit_response_assessment_day_is_detected() -> None:
    table = classify_table({
        "table_name": "clinical_features.html",
        "source_url": "https://example.invalid/clinical_features.html",
        "columns": ["patient_id", "best_response", "Response_Assessment_Day"],
        "rows": [{
            "patient_id": "P1",
            "best_response": "CR",
            "Response_Assessment_Day": "90",
        }],
    })
    assert table["endpoints"]["response_assessment_time_fields"] == [
        "Response_Assessment_Day"
    ]


def test_response_assessment_months_are_not_toxicity_onset_or_followup() -> None:
    table = classify_table({
        "table_name": "clinical_features.html",
        "source_url": "https://example.invalid/clinical_features.html",
        "columns": [
            "Patient ID", "Sample ID", "Broad ResponseTime (M)",
            "Granular ResponseTime (M)", "CRS Grade", "ICANS",
        ],
        "rows": [{
            "Patient ID": "P1",
            "Sample ID": "S1",
            "Broad ResponseTime (M)": "6",
            "Granular ResponseTime (M)": "6",
            "CRS Grade": "2",
            "ICANS": "0",
        }],
    })
    assert table["endpoints"]["timing_fields"] == []
    assert table["endpoints"]["response_assessment_time_fields"] == [
        "Broad ResponseTime (M)", "Granular ResponseTime (M)"
    ]


def test_explicit_crs_icans_onset_fields_are_toxicity_timing_fields() -> None:
    table = classify_table({
        "table_name": "toxicity.html",
        "source_url": "https://example.invalid/toxicity.html",
        "columns": ["patient_id", "CRS Grade", "CRS_Onset_Day", "ICANS_Followup_Day"],
        "rows": [{
            "patient_id": "P1",
            "CRS Grade": "2",
            "CRS_Onset_Day": "3",
            "ICANS_Followup_Day": "30",
        }],
    })
    assert table["endpoints"]["timing_fields"] == [
        "CRS_Onset_Day", "ICANS_Followup_Day"
    ]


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

def test_http_range_reader_rejects_full_file_response(monkeypatch) -> None:
    from scripts.zenodo_h5ad_obs_reader import HttpRangeFile

    class FakeResponse:
        status = 200
        headers = {}

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, size=-1):
            return b"not-range"

    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda *args, **kwargs: FakeResponse(),
    )
    reader = HttpRangeFile("https://example.invalid/large.h5ad", size_bytes=100)
    try:
        try:
            reader.read(4)
        except RuntimeError as exc:
            assert "HTTP Range unsupported" in str(exc)
        else:
            raise AssertionError("A full-file 200 response must be rejected")
    finally:
        reader.close()


def test_http_range_reader_enforces_cumulative_budget_before_next_request(monkeypatch) -> None:
    from scripts.zenodo_h5ad_obs_reader import HttpRangeFile

    calls = []

    class FakeHeaders(dict):
        pass

    class FakeResponse:
        status = 206

        def __init__(self, start: int, end: int):
            self.headers = FakeHeaders({"Content-Range": f"bytes {start}-{end}/8"})

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, size=-1):
            return b"ABCD"

    def fake_urlopen(request, **kwargs):
        calls.append(request.headers.get("Range"))
        return FakeResponse(0, 3)

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    reader = HttpRangeFile(
        "https://example.invalid/large.h5ad",
        size_bytes=8,
        block_size=4,
        max_transferred_bytes=4,
    )
    try:
        assert reader.read(4) == b"ABCD"
        assert reader.bytes_transferred == 4
        assert calls == ["bytes=0-3"]
        reader.seek(4)
        try:
            reader.read(4)
        except RuntimeError as exc:
            assert "no additional range request was sent" in str(exc)
        else:
            raise AssertionError("Cumulative byte budget must stop before another request")
        assert reader.bytes_transferred == 4
        assert calls == ["bytes=0-3"]
    finally:
        reader.close()


def test_http_range_reader_accepts_only_requested_partial_bytes(monkeypatch) -> None:
    from scripts.zenodo_h5ad_obs_reader import HttpRangeFile

    class FakeHeaders(dict):
        pass

    class FakeResponse:
        status = 206
        headers = FakeHeaders({"Content-Range": "bytes 0-3/10"})

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, size=-1):
            return b"ABCD"

    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda *args, **kwargs: FakeResponse(),
    )
    reader = HttpRangeFile(
        "https://example.invalid/large.h5ad",
        size_bytes=10,
        block_size=4,
    )
    try:
        assert reader.read(4) == b"ABCD"
        assert reader.bytes_transferred == 4
        assert reader.range_request_count == 1
        assert reader.seek(0) == 0
        assert reader.read(4) == b"ABCD"
        assert reader.bytes_transferred == 4
    finally:
        reader.close()

def test_linked_workflow_schema_extracts_patient_toxicity_and_response_fields() -> None:
    from scripts.screen_immunocar_atlas import extract_workflow_script_schema

    source = '''
patient_id = "Norm_Patient_Name"
metadata_columns = {
    "ICANS_Grade_Range": "ICANS_Grade_Range",
    "orig_ident": "Study",
    "ScFv": "ScFv",
    "CAR_Construct": "CAR_Construct",
    "CRS_Grade_Range": "CRS_Grade_Range",
}
icans_categories = {"0", "1-2", "3-4"}
SAMPLE, PATIENT, STUDY = "Product_norm", "Norm_Patient_Name", "orig_ident"
SEX, AGE, RESPONSE = "Sex", "Age_Range", "Max_Response"
FILTERS = {"Time_Point_Ranges": "Infusion_Product", "STATUS": "DISEASE"}
categories = ["NR", "CR"]
costimulation = ["CD28", "4-1BB"]
obs.groupby(patient_id)
'''
    schema = extract_workflow_script_schema(source, "fixture.py")
    assert schema["patient_identifier_field"] == "Norm_Patient_Name"
    assert "ICANS_Grade_Range" in schema["toxicity_endpoint_fields"]
    assert "CRS_Grade_Range" in schema["toxicity_endpoint_fields"]
    assert schema["response_endpoint_fields"] == ["Max_Response"]
    assert schema["timepoint_filter"] == {
        "field": "Time_Point_Ranges",
        "value": "Infusion_Product",
    }
    assert schema["icans_grade_categories"] == ["0", "1-2", "3-4"]
    assert schema["patient_level_grouping_logic_present"] is True
    assert schema["response_analysis_categories"] == ["NR", "CR"]
    assert schema["costimulation_domains_in_source_logic"] == ["CD28", "4-1BB"]


def test_api_route_parser_extracts_explicit_methods_only() -> None:
    from scripts.screen_immunocar_atlas import parse_documented_api_routes

    routes = parse_documented_api_routes(
        "GET /api/metadata/fields\nPOST /api/download\n"
        "GET /api/patients/{patient_id}",
        "https://car-t-atlas.igib.res.in/api-docs",
    )
    assert routes == [
        {"method": "GET", "url": "https://car-t-atlas.igib.res.in/api/metadata/fields"},
        {"method": "POST", "url": "https://car-t-atlas.igib.res.in/api/download"},
        {"method": "GET", "url": "https://car-t-atlas.igib.res.in/api/patients/{patient_id}"},
    ]

def test_range_reader_metadata_extraction_reports_no_patient_id_as_cell_level_only(monkeypatch) -> None:
    import io

    import numpy as np
    import pytest

    h5py = pytest.importorskip("h5py")
    from scripts import zenodo_h5ad_obs_reader as reader_module

    buffer = io.BytesIO()
    with h5py.File(buffer, "w") as atlas:
        obs = atlas.create_group("obs")
        obs.create_dataset("Product", data=np.asarray(["axi-cel", "axi-cel", "tisa-cel"], dtype="S"))
        obs.create_dataset("timepoint", data=np.asarray(["baseline", "baseline", "post"], dtype="S"))
        obs.create_dataset("orig_ident", data=np.asarray(["studyA", "studyA", "studyB"], dtype="S"))
        atlas.create_dataset("X", data=np.zeros((3, 2), dtype="float32"))
    payload = buffer.getvalue()

    class MemoryRangeFile(io.BytesIO):
        def __init__(self, url: str, size_bytes: int):
            super().__init__(payload)
            self.bytes_transferred = len(payload)
            self.range_request_count = 2
            self.max_transferred_bytes = reader_module.DEFAULT_RANGE_BUDGET

    monkeypatch.setattr(reader_module, "HttpRangeFile", MemoryRangeFile)
    result = reader_module.read_patient_obs_metadata({
        "key": "scVI_hub_adata.h5ad",
        "size": len(payload) + 8192,
        "links": {"self": "https://example.invalid/scVI_hub_adata.h5ad"},
    })

    assert result["status"] == "patient_identifier_field_missing"
    assert result["patient_level_rows_available"] is False
    assert result["expression_matrix_read"] is False
    assert result["cell_metadata_row_count"] == 3
    assert result["cell_level_metadata_fields"] == ["Product", "orig_ident", "timepoint"]
    assert result["cell_level_category_counts"]["Product"] == [
        {"value": "axi-cel", "count": 2},
        {"value": "tisa-cel", "count": 1},
    ]
    assert result["cell_level_category_counts"]["timepoint"] == [
        {"value": "baseline", "count": 2},
        {"value": "post", "count": 1},
    ]
    assert result["range_requests"] == 2
    assert result["range_bytes_transferred"] == len(payload)
    assert result["source_file_bytes_not_downloaded"] == 8192


def test_release_index_does_not_forward_github_token_to_signed_artifact_url(monkeypatch) -> None:
    import io
    import runpy
    import urllib.error
    import urllib.request
    from pathlib import Path

    monkeypatch.setenv("GITHUB_REPOSITORY", "owner/repository")
    monkeypatch.setenv("GH_TOKEN", "test-github-token")
    monkeypatch.setenv("TARGET_SHA", "a" * 40)
    script_path = Path(__file__).parents[1] / "scripts" / "build_release_evidence_index.py"
    namespace = runpy.run_path(str(script_path))
    signed_url = "https://signed-storage.example.invalid/artifact.zip"
    captured = {"storage_authorization": None}

    class FakeOpener:
        def open(self, request, timeout=90):
            assert request.full_url == "https://api.github.com/actions/artifacts/123/zip"
            assert request.get_header("Authorization") == "Bearer test-github-token"
            raise urllib.error.HTTPError(
                request.full_url,
                302,
                "Found",
                {"Location": signed_url},
                io.BytesIO(),
            )

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return b"artifact-zip-bytes"

    monkeypatch.setattr(
        urllib.request,
        "build_opener",
        lambda *handlers: FakeOpener(),
    )

    def fake_storage_urlopen(request, timeout=120):
        captured["storage_authorization"] = request.get_header("Authorization")
        assert request.full_url == signed_url
        return FakeResponse()

    monkeypatch.setattr(urllib.request, "urlopen", fake_storage_urlopen)
    payload = namespace["download_artifact_archive"](
        "https://api.github.com/actions/artifacts/123/zip"
    )

    assert payload == b"artifact-zip-bytes"
    assert captured["storage_authorization"] is None

def test_cell_level_selector_matches_product_study_and_timepoint_headers() -> None:
    from scripts.zenodo_h5ad_obs_reader import select_cell_level_metadata_fields

    assert select_cell_level_metadata_fields([
        "G2M.Score",
        "Product",
        "Product_norm",
        "orig_ident",
        "timepoint",
        "barcode",
        "barcode_timepoint",
    ]) == ["Product", "Product_norm", "orig_ident", "timepoint"]

def test_norm_patient_name_is_recognized_as_a_patient_identifier() -> None:
    grain, patient_field, unique_patients = row_grain(
        ["Norm_Patient_Name", "ICANS_Grade_Range"],
        [
            {"Norm_Patient_Name": "patient-A", "ICANS_Grade_Range": "0"},
            {"Norm_Patient_Name": "patient-B", "ICANS_Grade_Range": "1-2"},
        ],
    )
    assert grain == "patient-level rows (explicit patient/subject identifier)"
    assert patient_field == "Norm_Patient_Name"
    assert unique_patients == 2

def test_catalogue_therapy_field_does_not_satisfy_patient_level_toxicity_product_gate() -> None:
    table = classify_table({
        "table_name": "atlas_catalogue.csv",
        "source_url": "https://example.invalid/browse/by_study",
        "columns": ["Dataset", "CAR-T Therapy", "Target"],
        "rows": [{
            "Dataset": "Study-A",
            "CAR-T Therapy": "Axi-cel Therapy",
            "Target": "Anti-CD19",
        }],
    })
    result = toxicity_assessment({"table_summaries": [table]})
    assert result["observed_car_product_fields"] == ["CAR-T Therapy"]
    assert result["patient_level_car_product_fields"] == []
    assert result["conditions"]["CAR_product_or_construct_field"] is False
    assert result["field_level_screening"] == "INSUFFICIENT_FIELDS_IN_SCREENED_METADATA"

def test_sample_aggregation_requires_an_explicit_sample_id() -> None:
    table = {
        "table_name": "clinical_features.csv",
        "patient_identifier_field": "Patient ID",
        "row_grain": "sample-level rows with patient linkage",
        "columns": ["Patient ID", "Therapy", "Response"],
        "rows": [{"Patient ID": "private-patient-A", "Therapy": "Axi-cel", "Response": "CR"}],
    }
    assert aggregate_patient_table_from_samples(table) is None


def test_sample_aggregation_keeps_repeated_rows_for_the_same_sample() -> None:
    table = {
        "table_name": "clinical_features.csv",
        "patient_identifier_field": "Patient ID",
        "row_grain": "sample-level rows with patient linkage",
        "columns": ["Patient ID", "Sample ID", "Timepoint", "Therapy", "Response"],
        "rows": [
            {"Patient ID": "private-patient-A", "Sample ID": "S1", "Timepoint": "pre-treatment", "Therapy": "Axi-cel", "Response": "CR"},
            {"Patient ID": "private-patient-A", "Sample ID": "S1", "Timepoint": "pre-treatment", "Therapy": "Axi-cel", "Response": "CR"},
        ],
    }
    aggregate = aggregate_patient_table_from_samples(table)
    assert aggregate is not None
    assert len(aggregate["rows"]) == 1
    assert aggregate["patient_sample_selection"]["all_retained_patients_have_exactly_one_sample"] is True
    assert aggregate["patient_level_field_coverage"]["Timepoint"]["patients_with_one_consistent_value"] == 1
    assert aggregate["patient_level_field_coverage"]["Therapy"]["patients_with_one_consistent_value"] == 1
