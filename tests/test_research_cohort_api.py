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
