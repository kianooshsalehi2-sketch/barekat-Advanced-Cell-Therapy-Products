"""Tests for structured, redacted staging recovery evidence."""
from scripts.summarize_recovery_evidence import CHECK_GROUPS, build_report


def _complete_log() -> str:
    markers = [marker for group in CHECK_GROUPS.values() for marker in group]
    return "\n".join(
        [
            *markers,
            "patients=2:0123456789abcdef0123456789abcdef",
            "car_designs=2:1123456789abcdef0123456789abcdef",
            "simulations=2:2123456789abcdef0123456789abcdef",
            "production_protocols=2:3123456789abcdef0123456789abcdef",
            "batch_jobs=1:4123456789abcdef0123456789abcdef",
        ]
    )


def test_complete_ephemeral_recovery_log_is_reported_as_passed():
    report = build_report(
        _complete_log(),
        commit_sha="a" * 40,
        generated_at="2026-12-18T12:00:00+00:00",
    )

    assert report["overall_status"] == "passed"
    assert all(
        group["status"] == "passed"
        for group in report["evidence_groups"].values()
    )
    assert report["postgres_restore_fingerprints"]["patients"]["row_count"] == 2
    assert report["postgres_restore_fingerprints"]["batch_jobs"]["row_count"] == 1


def test_missing_backup_restore_markers_are_incomplete_not_passed():
    log_text = _complete_log().replace("POSTGRES BACKUP/RESTORE PASS", "")
    report = build_report(log_text, commit_sha="b" * 40)

    assert report["overall_status"] == "incomplete"
    assert report["evidence_groups"]["backup_restore"]["status"] == "incomplete"
    assert report["release_gates"]["offsite_database_backup_restore"] == "not_evidenced"


def test_explicit_recovery_failure_is_reported_as_failed():
    log_text = _complete_log() + "\nKeyError: 'STAGING_PATIENT_ID'"
    report = build_report(log_text, commit_sha="c" * 40)

    assert report["overall_status"] == "failed"
    assert report["evidence_groups"]["operational_recovery"]["status"] == "failed"


def test_ephemeral_ci_pass_never_claims_rpo_rto_or_offsite_restore():
    report = build_report(_complete_log(), commit_sha="d" * 40)

    assert report["release_gates"]["approved_rpo"] == "not_measured"
    assert report["release_gates"]["approved_rto"] == "not_measured"
    assert report["release_gates"]["offsite_object_store_snapshot_restore"] == "not_evidenced"
    assert report["scope"] == "ephemeral_ci_staging_only"
