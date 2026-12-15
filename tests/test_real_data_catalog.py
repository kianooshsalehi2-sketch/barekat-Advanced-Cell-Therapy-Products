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
