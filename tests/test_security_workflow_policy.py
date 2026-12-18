"""Regression checks for CI security-scan scope and supported action runtimes."""

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SECURITY_WORKFLOW = ROOT / ".github" / "workflows" / "security.yml"
CI_WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"


def test_secret_scanner_checks_complete_git_history_and_all_refs():
    workflow = SECURITY_WORKFLOW.read_text(encoding="utf-8")
    assert "fetch-depth: 0" in workflow
    assert "git --verbose --redact=100 --exit-code 2" in workflow
    assert '--log-opts="--full-history --all"' in workflow
    assert "gitleaks-full-history.sarif" in workflow
    assert "cellforge-full-history-gitleaks" in workflow


def test_primary_workflows_use_node24_compatible_github_actions():
    for path in (SECURITY_WORKFLOW, CI_WORKFLOW):
        workflow = path.read_text(encoding="utf-8")
        assert "actions/checkout@v7" in workflow
        assert "actions/setup-python@v7" in workflow
        assert "actions/upload-artifact@v7" in workflow
        assert "actions/checkout@v4" not in workflow
        assert "actions/setup-python@v5" not in workflow
        assert "actions/upload-artifact@v4" not in workflow
