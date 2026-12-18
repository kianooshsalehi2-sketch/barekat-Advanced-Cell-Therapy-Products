"""End-to-end tests for browser dashboard static assets."""

from pathlib import Path

from fastapi.testclient import TestClient

from barekat_cell_therapy.api.main import create_app


STATIC = Path(__file__).resolve().parents[1] / "static"


def test_dashboard_html_is_fully_delivered_with_security_headers():
    response = TestClient(create_app()).get("/dashboard/")
    expected = (STATIC / "index.html").read_bytes()
    assert response.status_code == 200
    assert response.content == expected
    assert int(response.headers["content-length"]) == len(expected)
    assert "default-src 'self'" in response.headers["content-security-policy"]
    assert response.headers["x-content-type-options"] == "nosniff"


def test_dashboard_javascript_is_fully_delivered_with_security_headers():
    response = TestClient(create_app()).get("/dashboard/research-console.js")
    expected = (STATIC / "research-console.js").read_bytes()
    assert response.status_code == 200
    assert response.content == expected
    assert int(response.headers["content-length"]) == len(expected)
    assert "default-src 'self'" in response.headers["content-security-policy"]
    assert response.headers.get("cache-control") != "no-store, private"


def test_dashboard_stylesheet_is_fully_delivered_with_security_headers():
    response = TestClient(create_app()).get("/dashboard/research-console.css")
    expected = (STATIC / "research-console.css").read_bytes()
    assert response.status_code == 200
    assert response.content == expected
    assert int(response.headers["content-length"]) == len(expected)
    assert "default-src 'self'" in response.headers["content-security-policy"]


def test_dashboard_favicon_is_fully_delivered_without_external_dependencies():
    response = TestClient(create_app()).get("/dashboard/favicon.svg")
    expected = (STATIC / "favicon.svg").read_bytes()
    assert response.status_code == 200
    assert response.content == expected
    assert int(response.headers["content-length"]) == len(expected)
    assert response.headers["content-type"].startswith("image/svg+xml")
