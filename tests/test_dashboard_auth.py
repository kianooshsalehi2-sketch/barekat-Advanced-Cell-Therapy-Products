"""Static safety checks for the dashboard authentication boundary."""

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_dashboard_keeps_access_token_in_memory_and_sends_bearer_header():
    app = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
    assert "let accessToken = null;" in app
    assert 'headers.Authorization = "Bearer " + accessToken' in app
    assert "localStorage" not in app
    assert "sessionStorage" not in app


def test_dashboard_disables_patient_and_therapy_actions_until_authenticated():
    app = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
    html = (ROOT / "static" / "index.html").read_text(encoding="utf-8")

    assert "setAuthenticatedState(false);" in app
    assert "setAuthenticatedState(true);" in app
    assert 'id="registerPatientButton" type="button" disabled' in html
    assert 'id="runPlanButton" type="button" disabled' in html
    assert 'id="logoutButton" class="secondary" type="button" disabled' in html


def test_dashboard_clears_in_memory_token_on_logout_and_unauthorized_response():
    app = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
    assert "accessToken = null;" in app
    assert "if (response.status === 401)" in app
    assert "logout();" in app
