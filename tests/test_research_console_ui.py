"""Regression checks for the static research console's safety and usability controls."""

from html.parser import HTMLParser
from pathlib import Path


CONSOLE = Path(__file__).resolve().parents[1] / "static" / "index.html"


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


def test_research_console_has_persistent_research_only_notice():
    parser = _console()
    notice = _element(parser, "governanceNotice")
    assert notice is not None
    content = CONSOLE.read_text(encoding="utf-8")
    assert "فقط پژوهشی" in content
    assert "CRS/ICANS/ICAHT" in content
    assert notice.get("aria-live") == "polite"


def test_patient_identifiers_are_constrained_and_non_identifying():
    parser = _console()
    for field_id in ("patientId", "planPatient"):
        field = _element(parser, field_id)
        assert field is not None
        assert field.get("maxlength") == "64"
        assert field.get("pattern") == "[A-Za-z0-9_-]{1,64}"
        assert field.get("autocomplete") == "off"
        assert "required" in field
    assert "اطلاعات هویتی" in CONSOLE.read_text(encoding="utf-8")


def test_antigen_expression_input_is_bounded():
    field = _element(_console(), "expr")
    assert field is not None
    assert field.get("type") == "number"
    assert field.get("min") == "0"
    assert field.get("max") == "100"
    assert "required" in field


def test_forms_use_submit_handlers_and_no_inline_javascript_handlers():
    parser = _console()
    element_ids = [attrs.get("id") for tag, attrs in parser.elements if tag == "form"]
    assert "registerForm" in element_ids
    assert "planForm" in element_ids
    assert not any(
        any(key.startswith("on") for key in attrs)
        for _, attrs in parser.elements
    )
    script = "".join(parser.script_text)
    assert 'addEventListener("submit"' in script


def test_api_request_handling_checks_status_and_avoids_cache():
    script = "".join(_console().script_text)
    assert "if(!response.ok)" in script
    assert 'cache:"no-store"' in script
    assert 'credentials:"same-origin"' in script
    assert "finally{button.disabled=false" in script


def test_output_uses_text_content_and_live_region():
    parser = _console()
    output = _element(parser, "out")
    assert output is not None
    assert output.get("aria-live") == "polite"
    assert "out.textContent" in "".join(parser.script_text)
