"""Tests for structured, redacted staging recovery evidence."""
from scripts.summarize_recovery_evidence import CHECK_GROUPS, build_report


def _complete_log() -> str:
    markers = [marker for group in CHECK_GROUPS.values() for marker in group]
    return "\n".join(
        [
            *markers,
            "POSTGRES BACKUP ARTIFACT: size_bytes=12345 sha256=" + "f" * 64,
            "patients=2:" + "0" * 64,
            "car_designs=2:" + "1" * 64,
            "simulations=2:" + "2" * 64,
            "production_protocols=2:" + "3" * 64,
            "batch_jobs=1:" + "4" * 64,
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
    assert len(report["postgres_restore_fingerprints"]["patients"]["sha256_fingerprint"]) == 64
    assert report["postgres_restore_fingerprints"]["batch_jobs"]["row_count"] == 1
    assert report["postgres_backup_artifact"]["size_bytes"] == 12345
    assert len(report["postgres_backup_artifact"]["sha256"]) == 64
    assert len(report["source_log_sha256"]) == 64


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


def test_backup_restore_requires_fingerprints_for_all_core_tables():
    log_text = _complete_log().replace("batch_jobs=1:" + "4" * 64, "")
    report = build_report(log_text, commit_sha="e" * 40)

    assert report["overall_status"] == "incomplete"
    assert report["evidence_groups"]["backup_restore"]["status"] == "incomplete"
    assert report["missing_postgres_fingerprint_tables"] == ["batch_jobs"]


def test_missing_source_log_is_never_reported_as_passed():
    report = build_report("", commit_sha="f" * 40, log_exists=False)

    assert report["overall_status"] == "incomplete"
    assert report["source_log_present"] is False
    assert report["source_log_sha256"] is None


def test_backup_restore_requires_postgres_backup_sha256_metadata():
    log_text = _complete_log().replace(
        "POSTGRES BACKUP ARTIFACT: size_bytes=12345 sha256=" + "f" * 64,
        "",
    )
    report = build_report(log_text, commit_sha="1" * 40)

    assert report["overall_status"] == "incomplete"
    assert "postgres_backup_sha256_and_size" in report["evidence_groups"]["backup_restore"]["missing_checks"]


def test_recovery_scripts_are_scoped_to_the_unique_staging_compose_project():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    staging = (root / "scripts" / "staging_smoke_test.sh").read_text(encoding="utf-8")
    for script_name in ("operational_recovery_check.sh", "backup_restore_smoke_test.sh"):
        script = (root / "scripts" / script_name).read_text(encoding="utf-8")
        assert 'COMPOSE_PROJECT_NAME' in script
        assert 'docker compose --project-name "$COMPOSE_PROJECT_NAME"' in script
        assert ': "${COMPOSE_PROJECT_NAME:?' in script
    assert 'export COMPOSE_PROJECT_NAME=' in staging
