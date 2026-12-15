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
    assert {"GSE267097", "GSE197268", "GSE200296", "GSE269379", "GSE216005"} <= accessions
    assert all("downloaded_files" not in cohort for cohort in payload["cohorts"])


def test_research_cohort_detail_preserves_unsuitable_toxicity_cohort_guardrails() -> None:
    client = TestClient(create_app())

    response = client.get("/api/v1/ml/research/cohorts/GSE200296")

    assert response.status_code == 200
    cohort = response.json()["cohort"]
    assert cohort["data_in_repository"] is False
    assert cohort["status"] == (
        "public_file_inventory_verified_intake_adapter_committed_not_run"
    )
    assert any("three no-CRS" in gate or "3 no-CRS" in gate for gate in cohort["quality_gates"])
    assert "exploratory" in cohort["permitted_use"].lower()


def test_research_cohort_catalog_returns_404_for_unknown_accession() -> None:
    client = TestClient(create_app())

    response = client.get("/api/v1/ml/research/cohorts/GSE000000")

    assert response.status_code == 404
