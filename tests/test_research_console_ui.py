"""Regression checks for the authenticated research console's safety and usability controls."""

from html.parser import HTMLParser
from pathlib import Path


CONSOLE = Path(__file__).resolve().parents[1] / "static" / "index.html"
EXPECTED_ANTIGENS = {"CD19", "CD20", "BCMA", "HER2", "EGFR", "PD-L1", "MUC1", "CEA"}


class ConsoleParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.elements = []
        self.script_text = []
        self.in_script = False

    def handle_starttag(self, tag, attrs):
        self.elements.append((tag, dict(attrs)))
        if tag == "script":
            self.in_script = True

    def handle_endtag(self, tag):
        if tag == "script":
            self.in_script = False

    def handle_data(self, data):
        if self.in_script:
            self.script_text.append(data)


def _console():
    parser = ConsoleParser()
    parser.feed(CONSOLE.read_text(encoding="utf-8"))
    return parser


def _element(parser, element_id):
    return next((attrs for _, attrs in parser.elements if attrs.get("id") == element_id), None)


def _script():
    return (CONSOLE.parent / "research-console.js").read_text(encoding="utf-8")


def test_research_console_has_persistent_research_only_notice():
    parser = _console()
    notice = _element(parser, "governanceNotice")
    assert notice is not None
    content = CONSOLE.read_text(encoding="utf-8")
    assert "فقط پژوهشی" in content
    assert "CRS/ICANS/ICAHT" in content
    assert notice.get("aria-live") == "polite"


def test_research_console_requires_login_and_displays_session_state():
    parser = _console()
    forms = {attrs.get("id") for tag, attrs in parser.elements if tag == "form"}
    assert "loginForm" in forms
    assert _element(parser, "loginEmail").get("type") == "email"
    assert _element(parser, "loginPassword").get("type") == "password"
    assert _element(parser, "sessionPanel") is not None
    assert _element(parser, "logoutButton") is not None
    assert "scientist" in _script() and "admin" in _script()


def test_authentication_token_is_memory_only_and_sent_as_bearer():
    script = _script()
    assert "let authToken=null" in script
    assert 'headers.Authorization="Bearer "+authToken' in script
    assert 'requestJson("/auth/login"' in script
    assert 'requestJson("/auth/me"' in script
    assert "localStorage" not in script
    assert "sessionStorage" not in script
    assert "cache:\"no-store\"" in script
    assert 'credentials:"same-origin"' in script


def test_patient_identifiers_are_constrained_and_non_identifying():
    parser = _console()
    for field_id in ("patientId", "planPatient"):
        field = _element(parser, field_id)
        assert field is not None
        assert field.get("maxlength") == "36"
        assert field.get("pattern") == "CFP_[0-9a-f]{32}"
        assert field.get("autocomplete") == "off"
        assert "readonly" in field
        assert "required" in field
    assert "شماره پرونده" in CONSOLE.read_text(encoding="utf-8")


def test_complete_v2_antigen_panel_and_hla_dosage_are_required():
    parser = _console()
    antigen_fields = [
        attrs for _, attrs in parser.elements
        if attrs.get("data-antigen") is not None
    ]
    assert {field["data-antigen"] for field in antigen_fields} == EXPECTED_ANTIGENS
    for field in antigen_fields:
        assert field.get("type") == "number"
        assert field.get("min") == "0"
        assert field.get("max") == "100"
        assert "required" in field
    for field_id in ("hla_a", "hla_drb"):
        field = _element(parser, field_id)
        assert field is not None
        assert field.get("min") == "0"
        assert field.get("max") == "2"
        assert field.get("step") == "1"
        assert "required" in field


def test_forms_use_submit_handlers_and_no_inline_javascript_handlers():
    parser = _console()
    element_ids = [attrs.get("id") for tag, attrs in parser.elements if tag == "form"]
    assert {"loginForm", "registerForm", "planForm"} <= set(element_ids)
    assert not any(
        any(key.startswith("on") for key in attrs)
        for _, attrs in parser.elements
    )
    script = _script()
    assert 'addEventListener("submit"' in script
    assert 'addEventListener("click"' in script


def test_api_request_handling_checks_status_uses_bearer_and_avoids_cache():
    script = _script()
    assert "if(!response.ok)" in script
    assert 'cache:"no-store"' in script
    assert 'credentials:"same-origin"' in script
    assert 'headers.Authorization="Bearer "+authToken' in script
    assert "finally{button.disabled=false" in script


def test_output_uses_text_content_and_live_region():
    parser = _console()
    output = _element(parser, "out")
    assert output is not None
    assert output.get("aria-live") == "polite"
    assert "out.textContent" in _script()


def test_research_console_loads_external_assets_without_inline_code():
    parser = _console()
    stylesheet = next(
        attrs for tag, attrs in parser.elements
        if tag == "link" and attrs.get("rel") == "stylesheet"
    )
    script = next(attrs for tag, attrs in parser.elements if tag == "script")
    assert stylesheet.get("href") == "/dashboard/research-console.css"
    assert script.get("src") == "/dashboard/research-console.js"
    assert parser.script_text == []
    assert not any(tag == "style" for tag, _ in parser.elements)
    assert (CONSOLE.parent / "research-console.css").is_file()
    assert (CONSOLE.parent / "research-console.js").is_file()


def test_research_console_logout_calls_server_revocation_endpoint():
    script = _script()
    assert 'requestJson("/auth/logout",{method:"POST"})' in script
    assert "توکن‌های قبلی این حساب در سرور باطل شدند" in script


def test_simulation_parameter_requires_a_positive_integer():
    parser = _console()
    dose = _element(parser, "doseCells")
    assert dose is not None
    assert dose.get("step") == "1"
    assert "Number.isInteger(dose_cells)" in _script()



def test_patient_reference_is_generated_with_browser_cryptographic_randomness():
    parser = _console()
    patient_id = _element(parser, "patientId")
    plan_patient = _element(parser, "planPatient")
    assert patient_id.get("pattern") == "CFP_[0-9a-f]{32}"
    assert plan_patient.get("pattern") == "CFP_[0-9a-f]{32}"
    assert "readonly" in patient_id
    assert "readonly" in plan_patient
    assert _element(parser, "generatePatientIdButton") is not None
    script = _script()
    assert "window.crypto.getRandomValues" in script
    assert 'const SAFE_ID=/^CFP_[0-9a-f]{32}$/' in script
