"""Regression checks for the authenticated research console's safety and usability controls."""

from html.parser import HTMLParser
from pathlib import Path
import re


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
    assert re.search(r"let authToken\s*=\s*null", script)
    assert re.search(r'headers\.Authorization\s*=\s*"Bearer "\s*\+\s*authToken', script)
    assert 'requestJson("/auth/login"' in script
    assert 'requestJson("/auth/me"' in script
    assert "localStorage" not in script
    assert "sessionStorage" not in script
    assert 'cache: "no-store"' in script
    assert 'credentials: "same-origin"' in script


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
    form_ids = [attrs.get("id") for tag, attrs in parser.elements if tag == "form"]
    assert {"loginForm", "registerForm", "planForm"} <= set(form_ids)
    assert not any(
        any(key.startswith("on") for key in attrs)
        for _, attrs in parser.elements
    )
    script = _script()
    assert 'addEventListener("submit"' in script
    assert 'addEventListener("click"' in script


def test_api_request_handling_checks_status_uses_bearer_and_avoids_cache():
    script = _script()
    assert "if (!response.ok)" in script
    assert 'cache: "no-store"' in script
    assert 'credentials: "same-origin"' in script
    assert re.search(r'headers\.Authorization\s*=\s*"Bearer "\s*\+\s*authToken', script)
    assert "finally {" in script and "button.disabled = false" in script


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
    assert 'requestJson("/auth/logout", { method: "POST" })' in script
    assert "ابطال سمت سرور تأیید شد" in script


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
    assert "const SAFE_ID = /^CFP_[0-9a-f]{32}$/" in script


def test_read_only_profile_panel_is_available_after_login_for_all_roles():
    parser = _console()
    assert _element(parser, "profileReadPanel") is not None
    assert _element(parser, "readProfileForm") is not None
    patient_id = _element(parser, "readProfileId")
    assert patient_id is not None
    assert patient_id.get("pattern") == "CFP_[0-9a-f]{32}"
    assert patient_id.get("maxlength") == "36"
    output = _element(parser, "profileReadOutput")
    assert output is not None and output.get("aria-live") == "polite"
    script = _script()
    assert 'setVisible("profileReadPanel", true)' in script
    assert '"/patients/" + encodeURIComponent(patientId)' in script
    assert 'method: "GET"' in script


def test_session_requires_active_server_identity_and_known_role():
    script = _script()
    assert 'const user = await requestJson("/auth/me", { method: "GET" })' in script
    assert "user.is_active !== true" in script
    assert "!ROLE_LEVEL[user.role]" in script
    assert "validUserId(user.user_id)" in script
    assert "currentUser = user;" in script


def test_role_capabilities_match_backend_role_hierarchy():
    script = _script()
    assert "const ROLE_LEVEL = { viewer: 1, clinician: 2, scientist: 3, admin: 4 };" in script
    assert "canManageProfiles: level >= ROLE_LEVEL.clinician" in script
    assert "canUseResearch: level >= ROLE_LEVEL.scientist" in script
    assert 'canAdminister: user?.role === "admin"' in script
    assert 'setVisible("profilePanel", caps.canManageProfiles)' in script
    assert 'setVisible("planPanel", caps.canUseResearch)' in script
    assert 'setVisible("adminPanel", caps.canAdminister)' in script


def test_admin_console_provisions_non_admin_accounts_only():
    parser = _console()
    assert _element(parser, "adminPanel") is not None
    assert _element(parser, "provisionUserForm") is not None
    assert _element(parser, "newUserEmail").get("type") == "email"
    assert _element(parser, "newUserPassword").get("minlength") == "8"
    assert _element(parser, "newUserRole") is not None
    script = _script()
    assert 'requestJson("/auth/register"' in script
    assert '["viewer", "clinician", "scientist"].includes(payload.role)' in script
    assert 'setVisible("adminPanel", caps.canAdminister)' in script


def test_admin_user_directory_populates_access_selectors_from_server():
    parser = _console()
    assert _element(parser, "adminUsersStatus") is not None
    assert _element(parser, "refreshUsersButton") is not None
    assert _element(parser, "grantUserId") is not None
    assert _element(parser, "revokeUserId") is not None
    script = _script()
    assert 'requestJson("/auth/users"' in script
    assert 'user.is_active === true' in script
    assert 'addOption(grantSelect, user.user_id, label, user.role)' in script
    assert 'addOption(revokeSelect, user.user_id, label)' in script
    assert 'if (caps.canAdminister) await loadAdminUsers()' in script


def test_admin_patient_access_grant_and_revoke_use_server_endpoints():
    parser = _console()
    for element_id in (
        "grantAccessForm", "grantPatientId", "grantUserId", "grantPermission",
        "revokeAccessForm", "revokePatientId", "revokeUserId"
    ):
        assert _element(parser, element_id) is not None
    script = _script()
    assert '"/access"' in script
    assert 'method: "POST"' in script
    assert 'method: "DELETE"' in script
    assert "window.confirm(" in script
    assert 'canAdminister: user?.role === "admin"' in script
    assert "adminUsers = users;" in script
    assert "currentUser?.user_id" in script


def test_dashboard_surfaces_operation_status_and_structured_health_failures():
    parser = _console()
    assert _element(parser, "operationStatusPanel") is not None
    assert _element(parser, "operationStatus").get("aria-live") == "polite"
    script = _script()
    assert "error.payload" in script
    assert "healthPayload.services" in script
    assert 'setText("apiStatus", formatHealth(healthPayload)' in script


def test_all_direct_dashboard_element_references_exist_and_ids_are_unique():
    parser = _console()
    html_ids = [attrs["id"] for _, attrs in parser.elements if "id" in attrs]
    assert len(html_ids) == len(set(html_ids)), "dashboard HTML contains duplicate IDs"
    referenced = set()
    for pattern in (
        r'byId\("([^"]+)"\)',
        r'setText\("([^"]+)"',
        r'setVisible\("([^"]+)"'
    ):
        referenced.update(re.findall(pattern, _script()))
    missing = sorted(referenced - set(html_ids))
    assert not missing, "dashboard JavaScript references missing HTML IDs: " + ", ".join(missing)


def test_dashboard_uses_text_rendering_not_html_injection():
    script = _script()
    assert "textContent" in script
    assert "innerHTML" not in script
    assert "localStorage" not in script
    assert "sessionStorage" not in script



def test_console_technical_section_headings_are_english_with_persian_explanations():
    content = CONSOLE.read_text(encoding="utf-8")
    for heading in (
        "Researcher Login",
        "Authorized Profile View",
        "Environment &amp; Model Status",
        "Research Profile Intake",
        "User &amp; Profile Access Management",
        "Research Workflow (Non-clinical)",
        "Research Output — No Clinical Interpretation",
    ):
        assert heading in content
    assert "ورود امن با حساب پژوهشی اختصاص‌یافته" in content
    assert "شناسه مستعار" in content


def test_console_css_has_formal_persian_font_fallback_and_accessible_responsive_focus():
    css = (CONSOLE.parent / "research-console.css").read_text(encoding="utf-8")
    assert '"Vazirmatn"' in css
    assert '"Noto Sans Arabic"' in css
    assert "prefers-reduced-motion:reduce" in css
    assert "--focus-ring" in css
    assert "min-height:44px" in css



def test_console_uses_self_hosted_vazirmatn_with_license_and_same_origin_csp():
    font = CONSOLE.parent / "fonts" / "Vazirmatn[wght].woff2"
    license_file = CONSOLE.parent / "fonts" / "OFL.txt"
    css = (CONSOLE.parent / "research-console.css").read_text(encoding="utf-8")
    middleware = (
        Path(__file__).resolve().parents[1]
        / "src" / "barekat_cell_therapy" / "api" / "middleware.py"
    ).read_text(encoding="utf-8")
    assert font.is_file() and font.stat().st_size > 50_000
    assert license_file.is_file() and "SIL OPEN FONT LICENSE" in license_file.read_text(encoding="utf-8")
    assert 'src:url("/dashboard/fonts/Vazirmatn[wght].woff2") format("woff2")' in css
    assert "font-src 'self'" in middleware


def test_login_requires_a_server_issued_one_time_human_challenge():
    parser = _console()
    challenge = _element(parser, "loginChallengeAnswer")
    assert challenge is not None
    assert challenge.get("inputmode") == "numeric"
    assert challenge.get("pattern") == "[0-9]{1,3}"
    assert "required" in challenge
    assert _element(parser, "loginChallengeQuestion") is not None
    assert _element(parser, "refreshLoginChallenge") is not None
    script = _script()
    assert 'requestJson("/auth/challenge"' in script
    assert '"X-Human-Challenge-ID": challengeId' in script
    assert '"X-Human-Challenge-Answer": challengeAnswer' in script
    assert "refreshHumanChallenge()" in script


def test_human_challenge_is_rate_limited_server_side_and_not_an_admin_ui_bypass():
    middleware = (
        Path(__file__).resolve().parents[1]
        / "src" / "barekat_cell_therapy" / "api" / "middleware.py"
    ).read_text(encoding="utf-8")
    auth = (
        Path(__file__).resolve().parents[1]
        / "src" / "barekat_cell_therapy" / "api" / "routes" / "auth.py"
    ).read_text(encoding="utf-8")
    assert '"/auth/challenge": (20, 60)' in middleware
    assert 'anyio.from_thread.run(_verify_human_challenge, request, human_challenge_id, human_challenge_answer)' in auth
    assert 'def login(' in auth and 'def register(' in auth
    assert "if not caller_is_admin:" in auth


def test_login_password_has_accessible_show_hide_control():
    parser = _console()
    password = _element(parser, "loginPassword")
    toggle = _element(parser, "toggleLoginPassword")
    assert password is not None and password.get("type") == "password"
    assert toggle is not None and toggle.get("type") == "button"
    assert toggle.get("aria-controls") == "loginPassword"
    assert toggle.get("aria-pressed") == "false"
    script = _script()
    assert 'byId("toggleLoginPassword").addEventListener("click"' in script
    assert 'passwordInput.type = isVisible ? "password" : "text"' in script


def test_first_time_user_guide_explains_role_gated_research_sections():
    parser = _console()
    guide = _element(parser, "firstUseGuide")
    assert guide is not None
    content = CONSOLE.read_text(encoding="utf-8")
    for section in (
        "Research Profile", "Authorized Profile View", "Research Workflow",
        "Environment &amp; Model Status", "User &amp; Profile Access Management",
        "Research-only boundary", "CRS/ICANS/ICAHT"
    ):
        assert section in content
    assert "دسترسی به ابزارها پس از ورود و بر اساس نقش" in content
