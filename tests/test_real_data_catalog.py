"""Integrity checks for the real-data intake catalog."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_real_dataset_snapshots_match_manifest():
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "validate_real_data.py")],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Raw-data integrity passed." in result.stdout
    assert '"integrity": "PASS"' in result.stdout


def test_candidate_external_cohort_is_not_approved_for_training():
    manifest = json.loads(
        (ROOT / "data" / "real" / "manifest.json").read_text(encoding="utf-8")
    )
    haradhvala = next(
        item for item in manifest["datasets"] if item["id"] == "Haradhvala"
    )
    assert haradhvala["status"] == (
        "external_validation_blocked_until_patient_label_and_product_mapping"
    )
    assert haradhvala["permitted_use"].startswith("Raw archival and schema audit only")

def test_moffitt_tumor_cohorts_are_orthogonal_candidates_not_direct_cfrna_validation():
    registry = json.loads(
        (ROOT / "data" / "real" / "candidate_studies.json").read_text(encoding="utf-8")
    )
    candidates = {item["accession"]: item for item in registry["candidates"]}
    for accession in ("GSE153437", "GSE153438"):
        item = candidates[accession]
        assert isinstance(item["data_in_repository"], bool)
        assert item["role"] == "independent_external_tumor_signature_validation_candidate"
        assert "not plasma cfrna" in item["permitted_use"].lower()
        assert any("patient overlap" in gate.lower() for gate in item["quality_gates"])
        if item["data_in_repository"]:
            assert item["expression_data_in_repository"] is True
            assert item["metadata_sample_mapping_review"] == "RECONCILED"
