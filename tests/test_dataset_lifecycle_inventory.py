"""Evidence-based four-stage lifecycle checks for the real-data source registry."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "data" / "real" / "candidate_studies.json"

REPOSITORY_DOWNLOAD_STATES = {
    "complete_in_repository",
    "derived_table_in_repository",
    "derived_research_export_in_repository",
    "metadata_only_in_repository",
}

IDENTIFICATION_STATES = {"identified", "user_supplied_source_unverified"}


def test_every_candidate_has_four_lifecycle_stages_and_unique_accession():
    registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
    candidates = registry["candidates"]

    assert registry["schema_version"] == 2
    assert len(candidates) >= 33
    accessions = [item["accession"] for item in candidates]
    assert len(accessions) == len(set(accessions))

    required_stages = {"identification", "download", "processing", "quality"}
    for item in candidates:
        lifecycle = item["lifecycle"]
        assert set(lifecycle) == required_stages
        assert lifecycle["identification"]["status"] in IDENTIFICATION_STATES
        for stage in required_stages - {"identification"}:
            assert isinstance(lifecycle[stage]["status"], str)
            assert lifecycle[stage]["status"]
        assert item["clinical_use_allowed"] is False
        assert lifecycle["quality"]["clinical_use_allowed"] is False
        assert lifecycle["quality"]["blockers"]


def test_repository_download_claims_are_backed_by_tracked_files():
    registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
    candidates = registry["candidates"]

    for item in candidates:
        download = item["lifecycle"]["download"]
        files = download["repository_files"]
        count = download["repository_file_count"]

        if download["status"] in REPOSITORY_DOWNLOAD_STATES:
            assert count > 0, item["accession"]
            assert files, item["accession"]
        else:
            assert count == 0, item["accession"]
            assert files == [], item["accession"]

        for relative in files + download["supporting_documents"]:
            path = Path(relative)
            assert not path.is_absolute()
            assert ".." not in path.parts
            assert (ROOT / path).is_file(), f"{item['accession']}: missing {relative}"


def test_known_validation_blockers_remain_explicit():
    registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
    candidates = {item["accession"]: item for item in registry["candidates"]}

    assert "GSE153670" in candidates
    assert "ZENODO-22903018" in candidates

    gse325315 = candidates["GSE325315"]["lifecycle"]
    assert gse325315["quality"]["status"] == "partial_weak_same_institution_holdout"

    haradhvala = candidates["GSE197268"]["lifecycle"]
    assert haradhvala["processing"]["status"] == "quarantined_label_semantics_unresolved"
    assert haradhvala["quality"]["status"] == "blocked"

    for accession in ("GSE153437", "GSE153438"):
        blockers = " ".join(candidates[accession]["lifecycle"]["quality"]["blockers"]).lower()
        assert "discordant" in blockers
        assert "independent cohorts" in blockers

    immunocar = candidates["ImmunoCAR-Atlas-43-Studies-2026"]["lifecycle"]
    assert immunocar["download"]["status"] == "portal_only_bulk_download_pending"
