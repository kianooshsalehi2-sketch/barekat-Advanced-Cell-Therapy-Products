"""Regression guards for destructive staging cleanup and test fixture ID formats."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_staging_compose_cleanup_is_scoped_to_a_unique_project():
    script = (ROOT / "scripts" / "staging_smoke_test.sh").read_text(encoding="utf-8")
    run_id = script.index('STAGING_RUN_ID="${BASHPID}-$(date +%s)"')
    project_env = script.index('export COMPOSE_PROJECT_NAME="cellforge-smoke-${STAGING_RUN_ID}"')
    compose = script.index('COMPOSE=(docker compose --project-name "$COMPOSE_PROJECT_NAME"')
    cleanup = script.index('cleanup() {')
    destructive = script.index('down -v --remove-orphans', cleanup)
    assert run_id < project_env < compose < cleanup < destructive
    assert "--project-name" in script


def test_integrated_validation_harness_uses_pseudonymous_patient_ids():
    source = (ROOT / "src" / "barekat_cell_therapy" / "validation" / "system_check.py").read_text(encoding="utf-8")
    assert '"CFP_00000000000000000000000000000001"' in source
    assert 'pid = f"CFP_{i + 1000:032x}"' in source
    assert 'f"CFP_{(i % n) + 1000:032x}"' in source
    assert '"NOPE"' not in source
