"""Security regression tests for release evidence artifact retrieval."""

from __future__ import annotations


def test_release_index_does_not_forward_github_token_to_signed_artifact_url(monkeypatch) -> None:
    import io
    import runpy
    import urllib.error
    import urllib.request
    from pathlib import Path

    monkeypatch.setenv("GITHUB_REPOSITORY", "owner/repository")
    monkeypatch.setenv("GH_TOKEN", "test-github-token")
    monkeypatch.setenv("TARGET_SHA", "a" * 40)
    script_path = Path(__file__).parents[1] / "scripts" / "build_release_evidence_index.py"
    namespace = runpy.run_path(str(script_path))
    signed_url = "https://signed-storage.example.invalid/artifact.zip"
    captured = {"storage_authorization": None}

    class FakeOpener:
        def open(self, request, timeout=90):
            assert request.full_url == "https://api.github.com/actions/artifacts/123/zip"
            assert request.get_header("Authorization") == "Bearer test-github-token"
            raise urllib.error.HTTPError(
                request.full_url,
                302,
                "Found",
                {"Location": signed_url},
                io.BytesIO(),
            )

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return b"artifact-zip-bytes"

    monkeypatch.setattr(
        urllib.request,
        "build_opener",
        lambda *handlers: FakeOpener(),
    )

    def fake_storage_urlopen(request, timeout=120):
        captured["storage_authorization"] = request.get_header("Authorization")
        assert request.full_url == signed_url
        return FakeResponse()

    monkeypatch.setattr(urllib.request, "urlopen", fake_storage_urlopen)
    payload = namespace["download_artifact_archive"](
        "https://api.github.com/actions/artifacts/123/zip"
    )

    assert payload == b"artifact-zip-bytes"
    assert captured["storage_authorization"] is None
