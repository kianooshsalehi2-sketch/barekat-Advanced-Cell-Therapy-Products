"""Tests for real-data manifest consistency checks."""

from barekat_cell_therapy.data.manifest import audit_candidate_manifest


def test_manifest_accepts_metadata_only_candidate(tmp_path):
    result = audit_candidate_manifest(
        {"candidates": [{"accession": "GSE_X", "data_in_repository": False}]},
        repo_root=tmp_path,
    )
    assert result["all_consistent"]


def test_manifest_accepts_tracked_payload_and_matching_sha(tmp_path):
    payload = tmp_path / "data" / "real" / "study" / "matrix.csv"
    payload.parent.mkdir(parents=True)
    payload.write_bytes(b"gene,sample\nA,1\n")

    import hashlib

    digest = hashlib.sha256(payload.read_bytes()).hexdigest()
    result = audit_candidate_manifest(
        {
            "candidates": [
                {
                    "accession": "GSE_X",
                    "data_in_repository": True,
                    "downloaded_files": [
                        {"file": "data/real/study/matrix.csv", "sha256": digest}
                    ],
                }
            ]
        },
        repo_root=tmp_path,
    )
    assert result["all_consistent"]
    assert result["results"][0]["tracked_file_count"] == 1


def test_manifest_rejects_true_flag_when_payload_is_missing(tmp_path):
    result = audit_candidate_manifest(
        {
            "candidates": [
                {
                    "accession": "GSE_MISSING",
                    "data_in_repository": True,
                    "downloaded_files": [
                        {
                            "file": "data/real/missing/matrix.csv",
                            "sha256": "0" * 64,
                        }
                    ],
                }
            ]
        },
        repo_root=tmp_path,
    )
    assert not result["all_consistent"]
    assert result["results"][0]["missing_file_count"] == 1


def test_manifest_rejects_false_flag_when_payload_exists(tmp_path):
    payload = tmp_path / "data" / "real" / "study" / "matrix.csv"
    payload.parent.mkdir(parents=True)
    payload.write_text("gene,sample\nA,1\n", encoding="utf-8")

    result = audit_candidate_manifest(
        {
            "candidates": [
                {
                    "accession": "GSE_X",
                    "data_in_repository": False,
                    "downloaded_files": [{"file": "data/real/study/matrix.csv"}],
                }
            ]
        },
        repo_root=tmp_path,
    )
    assert not result["all_consistent"]


def test_manifest_rejects_path_traversal(tmp_path):
    result = audit_candidate_manifest(
        {
            "candidates": [
                {
                    "accession": "GSE_BAD",
                    "data_in_repository": True,
                    "downloaded_files": [
                        {"file": "data/real/../../outside.csv"}
                    ],
                }
            ]
        },
        repo_root=tmp_path,
    )
    assert not result["all_consistent"]
