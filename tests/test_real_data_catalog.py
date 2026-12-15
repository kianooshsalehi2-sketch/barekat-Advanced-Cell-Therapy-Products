"""Integrity checks for the real-data intake catalog."""
import json
from pathlib import Path

from scripts.validate_real_data import audit_dataset

ROOT = Path(__file__).resolve().parents[1]


def test_real_dataset_snapshots_match_manifest():
    manifest = json.loads((ROOT / "data/real/manifest.json").read_text(encoding="utf-8"))
    assert {item["id"] for item in manifest["datasets"]} == {"GSE267097", "Haradhvala"}
    for dataset in manifest["datasets"]:
        result = audit_dataset(ROOT, dataset)
        assert result["integrity"] == "PASS"
        assert result["harmonization"] == "NOT_PERFORMED"
        assert result["model_training"] == "NOT_PERFORMED"


def test_candidate_external_cohort_is_not_approved_for_training():
    manifest = json.loads((ROOT / "data/real/manifest.json").read_text(encoding="utf-8"))
    haradhvala = next(item for item in manifest["datasets"] if item["id"] == "Haradhvala")
    assert haradhvala["status"] == "candidate_derived_subset_provenance_and_label_mapping_required"
    assert haradhvala["permitted_use"].startswith("raw archival only")
