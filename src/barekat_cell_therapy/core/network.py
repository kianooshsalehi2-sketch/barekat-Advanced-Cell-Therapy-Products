"""Constrained HTTPS transport for reviewed public research sources."""

from __future__ import annotations

import urllib.request
from urllib.parse import SplitResult, urlsplit
from urllib.request import Request

ALLOWED_PUBLIC_HTTPS_HOSTS = frozenset(
    {
        "ftp.ncbi.nlm.nih.gov",
        "eutils.ncbi.nlm.nih.gov",
        "raw.githubusercontent.com",
        "www.ncbi.nlm.nih.gov",
    }
)


def validate_public_https_url(url: str) -> SplitResult:
    """Accept only HTTPS URLs to the finite public-data host allow-list."""
    try:
        parsed = urlsplit(url)
        hostname = (parsed.hostname or "").lower().rstrip(".")
        port = parsed.port
    except ValueError as exc:
        raise ValueError("Invalid public-data URL") from exc

    if (
        parsed.scheme.lower() != "https"
        or hostname not in ALLOWED_PUBLIC_HTTPS_HOSTS
        or parsed.username is not None
        or parsed.password is not None
        or port not in (None, 443)
    ):
        raise ValueError("Public data downloads require an allow-listed HTTPS host")
    return parsed


class AllowlistedHTTPSRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Prevent redirects from escaping the reviewed HTTPS destination set."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_public_https_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_public_https(request: Request | str, *, timeout: float):
    """Open a URL after validating its scheme, destination host, and redirects."""
    url = request.full_url if isinstance(request, Request) else request
    validate_public_https_url(url)
    opener = urllib.request.build_opener(AllowlistedHTTPSRedirectHandler())
    return opener.open(request, timeout=timeout)
