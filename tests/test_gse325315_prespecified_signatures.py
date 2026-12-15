import json
from pathlib import Path


def test_prespecified_signature_definitions_are_pinned_and_well_formed():
    repository_root = Path(__file__).resolve().parents[1]
    signature_path = (
        repository_root
        / "data"
        / "real"
        / "GSE325315"
        / "GSE325315_prespecified_signatures.json"
    )
    payload = json.loads(signature_path.read_text(encoding="utf-8"))

    assert payload["source"]["repository"] == "conorloy/cfRNA_CAR_T"
    assert payload["source"]["commit"] == "d77d13bd58171b93383536d457bae50777a0755e"
    assert payload["source"]["genome_annotation"] == "GENCODE GRCh38 v38; versioned Ensembl gene IDs"
    assert set(payload["signatures"]) == {"LN", "FMAC", "TEX"}

    expected_counts = {"LN": 21, "FMAC": 20, "TEX": 20}
    for name, expected_count in expected_counts.items():
        signature = payload["signatures"][name]
        identifiers = signature["ensembl_ids"]
        assert signature["expected_feature_count"] == expected_count
        assert len(identifiers) == expected_count
        assert len(set(identifiers)) == expected_count
        assert all(identifier.startswith("ENSG") for identifier in identifiers)
