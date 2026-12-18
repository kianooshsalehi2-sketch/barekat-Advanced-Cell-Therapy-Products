"""Regression checks for the static research console's safety and usability controls."""

from pathlib import Path

from bs4 import BeautifulSoup


CONSOLE = Path(__file__).resolve().parents[1] / "static" / "index.html"


def _console():
    return BeautifulSoup(CONSOLE.read_text(encoding="utf-8"), "html.parser")


def test_research_console_has_persistent_research_only_notice():
    soup = _console()
    notice = soup.select_one("#governanceNotice")
    assert notice is not None
    assert "Research Only" in notice.get_text() or "فقط پژوهشی" in notice.get_text()
    assert "CRS/ICANS/ICAHT" in notice.get_text()


def test_patient_identifiers_are_constrained_and_non_identifying():
    soup = _console()
    for field_id in ("patientId", "planPatient"):
        field = soup.select_one(f"#{field_id}")
        assert field is not None
        assert field.get("maxlength") == "64"
        assert field.get("pattern") == "[A-Za-z0-9_-]{1,64}"
        assert field.get("autocomplete") == "off"
        assert field.has_attr("required")
    assert "اطلاعات هویتی" in soup.get_text()


def test_antigen_expression_input_is_bounded():
    field = _console().select_one("#expr")
    assert field is not None
    assert field.get("type") == "number"
    assert field.get("min") == "0"
    assert field.get("max") == "100"
    assert field.has_attr("required")


def test_forms_use_submit_handlers_and_no_inline_javascript_handlers():
    soup = _console()
    assert soup.select_one("form#registerForm") is not None
    assert soup.select_one("form#planForm") is not None
    assert not soup.select("[onclick], [onchange], [onsubmit]")
    script = soup.find("script")
    assert script is not None
    assert 'addEventListener("submit"' in script.get_text()


def test_api_request_handling_checks_status_and_avoids_cache():
    script = _console().find("script").get_text()
    assert "if(!response.ok)" in script
    assert 'cache:"no-store"' in script
    assert 'credentials:"same-origin"' in script
    assert "finally{button.disabled=false" in script


def test_output_uses_text_content_and_live_region():
    soup = _console()
    output = soup.select_one("#out")
    assert output is not None
    assert output.get("aria-live") == "polite"
    assert "out.textContent" in soup.find("script").get_text()
