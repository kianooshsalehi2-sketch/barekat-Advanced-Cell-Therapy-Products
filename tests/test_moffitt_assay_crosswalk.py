import csv
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CROSSWALK = ROOT / "data" / "real" / "GSE153439" / "moffitt_assay_crosswalk.csv"
CATALOG = ROOT / "data" / "real" / "candidate_studies.json"


def test_moffitt_assay_crosswalk_has_expected_specimen_overlap_and_label_agreement():
    with CROSSWALK.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))

    assert len(rows) == 15
    assert len({row["experiment_id"] for row in rows}) == 15
    assert len({row["gse153437_gsm"] for row in rows}) == 15
    assert len({row["gse153438_gsm"] for row in rows}) == 15
    assert all(row["response_label_agreement"] == "PASS" for row in rows)
    assert sum(row["neurotoxicity_label_agreement"] == "PASS" for row in rows) == 14

    discordant = [
        row for row in rows if row["neurotoxicity_label_agreement"] == "DISCORDANT"
    ]
    assert len(discordant) == 1
    assert discordant[0]["experiment_id"] == "EXP964RNA13"
    assert discordant[0]["gse153437_severe_neurotoxicity_grade3_4"] == "High"
    assert discordant[0]["gse153438_neurotoxicity"] == "Low"


def test_candidate_registry_preserves_paired_assay_limits():
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    for accession in ("GSE153437", "GSE153438"):
        candidate = next(item for item in catalog["candidates"] if item["accession"] == accession)
        audit = candidate["assay_pairing_audit"]
        assert audit["shared_experiment_id_count"] == 15
        assert audit["response_label_agreement"]["matched"] == 15
        assert audit["neurotoxicity_label_agreement"]["matched"] == 14
        assert audit["neurotoxicity_label_agreement"]["status"] == "REVIEW_REQUIRED"
        assert candidate["status"] == "sample_metadata_audited_assay_overlap_reconciled_expression_ingestion_pending"
