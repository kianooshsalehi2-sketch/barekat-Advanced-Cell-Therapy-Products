"""Regression guards for destructive staging cleanup and test fixture ID formats."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_staging_compose_cleanup_is_scoped_to_a_unique_project():
    script = (ROOT / "scripts" / "staging_smoke_test.sh").read_text(encoding="utf-8")
    run_id = script.index('STAGING_RUN_ID="${BASHPID}-$(date +%s)"')
    compose = script.index('COMPOSE=(docker compose --project-name "cellforge-smoke-${STAGING_RUN_ID}"')
    cleanup = script.index('docker compose', script.index('cleanup()'))
    destructive = script.index('down -v --remove-orphans')
    assert run_id < compose < cleanup < destructive
    assert "--project-name" in script


def test_integrated_validation_harness_uses_pseudonymous_patient_ids():
    source = (ROOT / "src" / "barekat_cell_therapy" / "validation" / "system_check.py").read_text(encoding="utf-8")
    assert '"CFP_00000000000000000000000000000001"' in source
    assert 'pid = f"CFP_{i:032x}"' in source
    assert 'f"CFP_{i % n:032x}"' in source
    assert '"NOPE"' not in source
