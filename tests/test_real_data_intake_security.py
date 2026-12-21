"""Security tests for the public research-data downloader URL policy."""

import pytest

from scripts.real_data_intake.intake import validate_download_url


def test_geo_download_accepts_only_approved_https_host():
    url = "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE267nnn/GSE267097/file.tsv.gz"
    assert validate_download_url(url) == url


@pytest.mark.parametrize(
    "url",
    [
        "http://ftp.ncbi.nlm.nih.gov/geo/file.tsv.gz",
        "file:///etc/passwd",
        "ftp://ftp.ncbi.nlm.nih.gov/geo/file.tsv.gz",
        "https://example.com/private",
        "https://localhost/admin",
        "https://user:password@ftp.ncbi.nlm.nih.gov/file",
        "https://ftp.ncbi.nlm.nih.gov:8443/file",
    ],
)
def test_geo_download_rejects_unapproved_scheme_host_or_authority(url):
    with pytest.raises(ValueError):
        validate_download_url(url)
