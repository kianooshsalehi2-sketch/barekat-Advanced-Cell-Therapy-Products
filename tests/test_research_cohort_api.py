"""Tests for the read-only research cohort catalog API."""

from fastapi.testclient import TestClient

from barekat_cell_therapy.api.main import create_app


def test_research_cohort_catalog_exposes_only_research_metadata() -> None:
    client = TestClient(create_app())

    response = client.get("/api/v1/ml/research/cohorts")

    assert response.status_code == 200
    payload = response.json()
    assert payload["product"] == "CellForge"
    assert payload["scope"] == "research_only"
    assert payload["clinical_use"] is False
    assert payload["patient_level_data_returned"] is False
    accessions = {cohort["accession"] for cohort in payload["cohorts"]}
    assert {"GSE267097", "GSE197268", "GSE200296", "GSE269379", "GSE216005", "GSE273170", "GSE290722"} <= accessions
    assert all("downloaded_files" not in cohort for cohort in payload["cohorts"])


def test_research_cohort_detail_preserves_unsuitable_toxicity_cohort_guardrails() -> None:
    client = TestClient(create_app())

    response = client.get("/api/v1/ml/research/cohorts/GSE200296")

    assert response.status_code == 200
    cohort = response.json()["cohort"]
    assert isinstance(cohort["data_in_repository"], bool)
    assert cohort["status"]
    assert any("three no-CRS" in gate or "3 no-CRS" in gate for gate in cohort["quality_gates"])
    assert "exploratory" in cohort["permitted_use"].lower()


def test_deboer_dutch_icaht_candidate_is_visible_as_not_acquired() -> None:
    client = TestClient(create_app())

    response = client.get("/api/v1/ml/research/cohorts")

    assert response.status_code == 200
    cohort = next(
        item for item in response.json()["cohorts"]
        if item["accession"] == "DEBOER_NETHERLANDS_245_CD19_ICAHT_2025"
    )
    assert cohort["data_in_repository"] is False
    assert cohort["metadata_in_repository"] is False
    assert "unverified" in cohort["status"]
    assert any("day-relative" in gate for gate in cohort["quality_gates"])


def test_cell_therapy_consortium_late_cytopenia_candidate_is_not_ticaht_validation() -> None:
    client = TestClient(create_app())

    response = client.get(
        "/api/v1/ml/research/cohorts/CELL_THERAPY_CONSORTIUM_LATE_CYTOPENIA_444_2026"
    )

    assert response.status_code == 200
    cohort = response.json()["cohort"]
    assert cohort["data_in_repository"] is False
    assert cohort["metadata_in_repository"] is False
    assert "not a t-icaht validation cohort" in cohort["permitted_use"].lower()
    assert any("granular platelet" in gate.lower() for gate in cohort["quality_gates"])
    assert cohort["patient_count"] == 444
    assert cohort["complete_hematology_count"] == 307
    assert cohort["late_neutropenic_icaht_count"] == 103


def test_proteomics_preprint_candidate_is_separate_and_not_acquired() -> None:
    client = TestClient(create_app())

    response = client.get(
        "/api/v1/ml/research/cohorts/IRAJIZAD_PREINFUSION_PROTEOMICS_CRS_ICANS_98_2026"
    )

    assert response.status_code == 200
    cohort = response.json()["cohort"]
    assert cohort["data_in_repository"] is False
    assert cohort["metadata_in_repository"] is False
    assert "preprint" in cohort["source_type"].lower()
    assert cohort["reported_external_auc"] == {"CRS": 0.76, "ICANS": 0.67}
    assert "reasonable request" in cohort["data_access"].lower()
    assert cohort["discovery_cohort_count"] == 39
    assert cohort["test_cohort_count"] == 59
    assert any("serum" in gate.lower() and "plasma" in gate.lower() for gate in cohort["quality_gates"])


def test_rejeski_ticaht_development_and_external_cohorts_are_kept_separate() -> None:
    client = TestClient(create_app())

    response = client.get(
        "/api/v1/ml/research/cohorts/REJESKI_T_ICAHT_744_AND_599_2025"
    )

    assert response.status_code == 200
    cohort = response.json()["cohort"]
    assert cohort["data_in_repository"] is False
    assert cohort["patient_count"] == 744
    assert cohort["development_center_count"] == 4
    assert cohort["external_validation_patient_count"] == 599
    assert cohort["external_validation_cohort_count"] == 3
    assert sum(item["patient_count"] for item in cohort["external_validation_cohorts"]) == 599
    assert "reasonable request" in cohort["data_access"].lower()
    assert "not an independent holdout" in " ".join(cohort["quality_gates"]).lower()
    assert cohort["source_code_url"].endswith("T-ICAHT-Grading")


def test_rennes_icaht_cohort_requires_platelet_series_confirmation() -> None:
    client = TestClient(create_app())

    response = client.get(
        "/api/v1/ml/research/cohorts/CHU_RENNES_ICAHT_169_2026"
    )

    assert response.status_code == 200
    cohort = response.json()["cohort"]
    assert cohort["patient_count"] == 169
    assert cohort["data_in_repository"] is False
    assert "platelet" in cohort["permitted_use"].lower()
    assert any("unconfirmed" in gate.lower() for gate in cohort["quality_gates"])
    assert "not public" in cohort["data_access"].lower()


def test_gse325315_exposes_final_publication_metadata_without_confusing_author_auc() -> None:
    client = TestClient(create_app())

    response = client.get("/api/v1/ml/research/cohorts/GSE325315")

    assert response.status_code == 200
    cohort = response.json()["cohort"]
    assert cohort["patient_count"] == 91
    assert cohort["sample_count"] == 91
    assert cohort["publication_date"] == "2026-03-18"
    assert cohort["publication_date_source"].startswith("Final journal article")
    assert cohort["publication_model_result"]["reported_median_test_auc"] == 0.73
    assert "not directly comparable" in cohort["publication_model_result"]["note"]
    assert cohort["data_in_repository"] is True


def test_rade_bcma_atlas_separates_patients_samples_and_open_download_status() -> None:
    client = TestClient(create_app())

    response = client.get(
        "/api/v1/ml/research/cohorts/RADE_BCMA_SINGLE_CELL_ATLAS_61_2026"
    )

    assert response.status_code == 200
    cohort = response.json()["cohort"]
    assert cohort["patient_count"] == 61
    assert cohort["specimen_count"] == 135
    assert cohort["linked_geo_sample_record_count"] == 100
    assert cohort["data_in_repository"] is False
    assert cohort["public_repository"] == "Zenodo"
    assert cohort["public_package_size_gb"] == 25.9
    assert "not pretreatment plasma cfrna" in cohort["permitted_use"].lower()
    assert "TCR/BCR" in " ".join(cohort["quality_gates"])


def test_maura_and_hosoya_bcma_cohorts_are_modality_limited() -> None:
    client = TestClient(create_app())

    maura = client.get(
        "/api/v1/ml/research/cohorts/MAURA_BCMA_IDENTITY_ESCAPE_102_2026"
    )
    assert maura.status_code == 200
    maura_cohort = maura.json()["cohort"]
    assert maura_cohort["patient_count"] == 102
    assert maura_cohort["car_t_patient_count"] == 77
    assert maura_cohort["tce_patient_count"] == 26
    assert maura_cohort["wgs_sample_count"] == 114
    assert maura_cohort["wes_sample_count"] == 10
    assert maura_cohort["data_in_repository"] is False
    assert "controlled access" in maura_cohort["data_access"].lower()
    assert any("do not supply pretreatment plasma cfRNA" in gate.lower() for gate in maura_cohort["quality_gates"])

    hosoya = client.get(
        "/api/v1/ml/research/cohorts/HOSOYA_BCMA_CTDNA_CAR_CFDNA_64_2025"
    )
    assert hosoya.status_code == 200
    hosoya_cohort = hosoya.json()["cohort"]
    assert hosoya_cohort["patient_count"] == 64
    assert hosoya_cohort["specimen_count"] == 412
    assert hosoya_cohort["bcma_car_t_patient_count"] == 36
    assert "cfDNA/ctDNA" in hosoya_cohort["permitted_use"]
    assert "not cfRNA" in hosoya_cohort["permitted_use"]


def test_atanackovic_and_gse290061_distinguish_patient_count_from_geo_records() -> None:
    client = TestClient(create_app())

    atan = client.get(
        "/api/v1/ml/research/cohorts/ATANACKOVIC_BCMA_CAR_T_BIOMONITORING_39_2025"
    )
    assert atan.status_code == 200
    atan_cohort = atan.json()["cohort"]
    assert atan_cohort["patient_count"] == 39
    assert atan_cohort["repository_sample_count"] == 5
    assert atan_cohort["linked_geo_accessions"] == ["GSE298011", "GSE298012"]
    assert atan_cohort["data_in_repository"] is False

    gse = client.get("/api/v1/ml/research/cohorts/GSE290061")
    assert gse.status_code == 200
    gse_cohort = gse.json()["cohort"]
    assert gse_cohort["patient_count"] == 3
    assert gse_cohort["repository_sample_count"] == 22
    assert "not plasma cfrna" in gse_cohort["permitted_use"].lower()


def test_ega_infusion_product_dataset_exposes_correct_dac_and_related_record_counts() -> None:
    client = TestClient(create_app())

    response = client.get(
        "/api/v1/ml/research/cohorts/EGA_CD19_CAR_T_INFUSION_PRODUCT_59_LBCL"
    )

    assert response.status_code == 200
    cohort = response.json()["cohort"]
    assert cohort["repository_sample_count"] == 59
    assert cohort["data_in_repository"] is False
    assert "EGAC00001002990" in cohort["data_access"]
    assert any(
        item["accession"] == "EGAD00001006327"
        and item["dac"] == "EGAC00001001685"
        for item in cohort["related_dataset_details"]
    )
    assert "not plasma cfRNA" in cohort["permitted_use"]


def test_research_cohort_catalog_returns_404_for_unknown_accession() -> None:
    client = TestClient(create_app())

    response = client.get("/api/v1/ml/research/cohorts/GSE000000")

    assert response.status_code == 404



def test_catalog_exposes_metadata_only_status_for_toxicity_cohorts() -> None:
    client = TestClient(create_app())

    response = client.get("/api/v1/ml/research/cohorts")
    assert response.status_code == 200
    cohorts = {item["accession"]: item for item in response.json()["cohorts"]}

    for accession in ("GSE269379", "GSE216005"):
        cohort = cohorts[accession]
        assert cohort["data_in_repository"] is False
        assert cohort["metadata_in_repository"] is True
        assert cohort["metadata_sample_mapping_review"] == "PENDING"
        assert cohort["metadata_files"]
        assert cohort["metadata_intake_report_file"] == (
            f"data/real/{accession}/metadata_intake_report.json"
        )
        assert cohort["permitted_use"].lower().find("mechanistic") >= 0



def test_haematologica_plasma_mirna_candidate_is_discoverable_without_patient_data() -> None:
    client = TestClient(create_app())

    response = client.get("/api/v1/ml/research/cohorts/Haematologica-2026-miRNA-53")

    assert response.status_code == 200
    payload = response.json()
    assert payload["scope"] == "research_only"
    assert payload["clinical_use"] is False
    assert payload["patient_level_data_returned"] is False
    cohort = payload["cohort"]
    assert cohort["source_type"].startswith("Peer-reviewed prospective")
    assert cohort["cohort_design"]["total_patients"] == 53
    assert cohort["cohort_design"]["assay_feature_count"] == 573
    assert cohort["timepoint"] == "Pre-lymphodepletion plasma; small-RNA sequencing"
    assert len(cohort["supplement_urls"]) == 2
    assert cohort["sra_biosample_accession_range"] == "SAMN39307284-SAMN39307344"
    assert cohort["sra_biosample_accession_count"] == 61
    assert "clinical cohort contains 53 patients" in cohort["sra_reconciliation_note"]
    assert "not direct validation" in cohort["permitted_use"].lower()
    assert "downloaded_files" not in cohort


def test_gse273170_candidate_keeps_modality_and_access_restrictions_explicit() -> None:
    client = TestClient(create_app())
    response = client.get("/api/v1/ml/research/cohorts/GSE273170")
    assert response.status_code == 200
    cohort = response.json()["cohort"]
    assert cohort["cohort_design"]["published_patient_count"] == 50
    assert cohort["cohort_design"]["geo_sample_records"] == 81
    assert cohort["dbgap_accession"] == "phs002922.v2"
    assert "not plasma cfrna" in cohort["permitted_use"].lower()
    assert any("patient-level cross-study overlap" in gate for gate in cohort["quality_gates"])
    assert "downloaded_files" not in cohort


def test_gse273170_catalog_exposes_alias_mismatch_as_a_blocker() -> None:
    client = TestClient(create_app())
    response = client.get("/api/v1/ml/research/cohorts/GSE273170")
    assert response.status_code == 200
    cohort = response.json()["cohort"]
    assert cohort["metadata_sample_mapping_review"] == "BLOCKED_ALIAS_COUNT_MISMATCH"
    assert cohort["cohort_design"]["observed_unique_geo_subject_aliases"] == 10
    assert "40-patient discrepancy" in " ".join(cohort["quality_gates"])


def test_gse290722_catalog_preserves_response_code_semantics() -> None:
    client = TestClient(create_app())
    response = client.get("/api/v1/ml/research/cohorts/GSE290722")
    assert response.status_code == 200
    cohort = response.json()["cohort"]
    assert cohort["cohort_design"]["outcome_consent_patients"] == 29
    assert cohort["cohort_design"]["published_outcome_counts"] == {"LtR": 13, "R": 8, "NR": 8}
    assert cohort["cohort_design"]["response_code_map"]["R"] == "Relapsed"
    assert "R means Relapsed, not Responder" in cohort["permitted_use"]
    assert "downloaded_files" not in cohort



def test_trl5_readiness_endpoint_exposes_five_aggregate_gates_only() -> None:
    client = TestClient(create_app())

    response = client.get("/api/v1/ml/research/trl5/readiness")

    assert response.status_code == 200
    payload = response.json()
    assert payload["product"] == "CellForge"
    assert payload["whole_product_trl"] == "TRL 4"
    assert payload["target_trl"] == "TRL 5"
    assert payload["acceptance_decision"] == "NOT_ACCEPTED"
    assert payload["clinical_use"] is False
    assert payload["patient_level_data_returned"] is False
    assert len(payload["gates"]) == 5
    assert {item["id"] for item in payload["gates"]} == {
        "response_external_validation", "toxicity_cohorts",
        "research_user_demonstration", "operations_security", "phi_encryption",
    }
    assert all(item["status"] in {"BLOCKED", "PARTIAL", "NOT_STARTED"} for item in payload["gates"])
    assert "patient_ids" not in str(payload).lower()
