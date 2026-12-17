"""Tests for the constrained public-data HTTPS client."""

import urllib.request

import pytest

from barekat_cell_therapy.core.network import (
    ALLOWED_PUBLIC_HTTPS_HOSTS,
    AllowlistedHTTPSRedirectHandler,
    open_public_https,
    validate_public_https_url,
)


@pytest.mark.parametrize(
    "url",
    [
        "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE200nnn/",
        "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi",
        "https://raw.githubusercontent.com/conorloy/cfRNA_CAR_T/main/README.md",
    ],
)
def test_reviewed_public_https_sources_are_allowed(url):
    parsed = validate_public_https_url(url)
    assert parsed.scheme == "https"
    assert parsed.hostname in ALLOWED_PUBLIC_HTTPS_HOSTS


@pytest.mark.parametrize(
    "url",
    [
        "http://ftp.ncbi.nlm.nih.gov/file",
        "file:///etc/passwd",
        "ftp://ftp.ncbi.nlm.nih.gov/file",
        "https://127.0.0.1/private",
        "https://localhost/private",
        "https://example.com/private",
        "https://ftp.ncbi.nlm.nih.gov.evil.example/file",
        "https://user:password@ftp.ncbi.nlm.nih.gov/file",
        "https://ftp.ncbi.nlm.nih.gov:8443/file",
    ],
)
def test_untrusted_schemes_hosts_and_authorities_are_rejected(url):
    with pytest.raises(ValueError, match="allow-listed HTTPS host"):
        validate_public_https_url(url)


def test_redirect_handler_rejects_untrusted_redirect_destination():
    handler = AllowlistedHTTPSRedirectHandler()
    request = urllib.request.Request("https://ftp.ncbi.nlm.nih.gov/source")
    with pytest.raises(ValueError, match="allow-listed HTTPS host"):
        handler.redirect_request(
            request, None, 302, "Found", {}, "https://attacker.example/collect"
        )


def test_redirect_handler_accepts_allowlisted_https_destination():
    handler = AllowlistedHTTPSRedirectHandler()
    request = urllib.request.Request("https://ftp.ncbi.nlm.nih.gov/source")
    redirected = handler.redirect_request(
        request, None, 302, "Found", {}, "https://raw.githubusercontent.com/org/repo/file"
    )
    assert redirected is not None
    assert redirected.full_url.startswith("https://raw.githubusercontent.com/")


def test_open_public_https_validates_before_network_access(monkeypatch):
    called = False

    class FakeOpener:
        def open(self, request, timeout):
            nonlocal called
            called = True
            return (request.full_url, timeout)

    monkeypatch.setattr(urllib.request, "build_opener", lambda *handlers: FakeOpener())
    request = urllib.request.Request("https://ftp.ncbi.nlm.nih.gov/geo/test")
    assert open_public_https(request, timeout=5) == (
        "https://ftp.ncbi.nlm.nih.gov/geo/test",
        5,
    )
    assert called

    with pytest.raises(ValueError):
        open_public_https("file:///etc/passwd", timeout=5)
