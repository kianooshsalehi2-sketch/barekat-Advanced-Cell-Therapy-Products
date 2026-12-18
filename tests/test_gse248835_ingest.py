"""Schema and fail-closed tests for the GSE248835 public tumor-expression intake."""
import gzip
import hashlib
import io
from pathlib import Path
import pytest
from scripts.ingest_gse248835_tumor_nano import audit_cohort, parse_series_matrix, run


def _write_matrix(path: Path):
    with gzip.open(path, "wt", encoding="utf-8", newline="") as stream:
        stream.write("!Sample_geo_accession\tGSM000001\tGSM000002\n")
        stream.write('!Sample_title\t"Sample A"\t"Sample B"\n')
        stream.write('!Sample_characteristics_ch1\t"treatment arm: Axicabtagene Ciloleucel"\t"treatment arm: Axicabtagene Ciloleucel"\n')
        stream.write('!Sample_characteristics_ch1\t"visit: Screening"\t"visit: Screening"\n')
        stream.write("!series_matrix_table_begin\n")
        stream.write("ID_REF\tGSM000001\tGSM000002\n")
        stream.write("1\t1.1\t2.2\n")
        stream.write("!series_matrix_table_end\n")


def test_series_matrix_parser_preserves_sample_order_and_characteristics(tmp_path):
    matrix = tmp_path / "series_matrix.txt.gz"
    _write_matrix(matrix)
    samples, features = parse_series_matrix(matrix, expected_features=1)
    assert [row["geo_accession"] for row in samples] == ["GSM000001", "GSM000002"]
    assert samples[0]["treatmentarm"] == "Axicabtagene Ciloleucel"
    assert samples[0]["visit"] == "Screening"
    assert features == [("1", ["1.1", "2.2"])]


def test_series_matrix_parser_rejects_misaligned_sample_columns(tmp_path):
    matrix = tmp_path / "bad.txt.gz"
    with gzip.open(matrix, "wt", encoding="utf-8") as stream:
        stream.write("!Sample_geo_accession\tGSM000001\tGSM000002\n")
        stream.write("!series_matrix_table_begin\n")
        stream.write("ID_REF\tGSM000001\n1\t1.0\n!series_matrix_table_end\n")
    with pytest.raises(ValueError, match="do not align with sample metadata"):
        parse_series_matrix(matrix, expected_features=1)


def test_cohort_audit_refuses_unmatched_cohort_size():
    with pytest.raises(ValueError, match="Expected 256 samples"):
        audit_cohort([{"geo_accession": "GSM1"}], [("1", ["1.0"])])


def test_run_uses_single_series_matrix_and_writes_provenance(tmp_path, monkeypatch):
    from scripts import ingest_gse248835_tumor_nano as intake

    data_dir = tmp_path / "GSE248835"
    out_dir = tmp_path / "evidence"

    def fake_download(url, destination, max_bytes=50_000_000):
        if url == intake.SERIES_MATRIX_URL:
            source = (
                "!Sample_geo_accession\tGSM000001\tGSM000002\n"
                '!Sample_title\t"Sample A"\t"Sample B"\n'
                '!Sample_characteristics_ch1\t"treatment arm: Axicabtagene Ciloleucel"\t'
                '"treatment arm: Standard of Care Chemotherapy"\n'
                '!Sample_characteristics_ch1\t"visit: Screening"\t"visit: Screening"\n'
                "!series_matrix_table_begin\n"
                "ID_REF\tGSM000001\tGSM000002\n"
                "1\t5.2\t4.4\n"
                "!series_matrix_table_end\n"
            )
            payload = gzip.compress(source.encode("utf-8"))
        elif url == intake.PLATFORM_SOFT_URL:
            payload = gzip.compress(
                b"!platform_table_begin\nID\tGene Symbol\n1\tTEST1\n!platform_table_end\n"
            )
        else:
            raise AssertionError(f"Unexpected GEO source URL: {url}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(payload)
        return {
            "url": url,
            "path": str(destination),
            "bytes": len(payload),
            "sha256": hashlib.sha256(payload).hexdigest(),
        }

    monkeypatch.setattr(intake, "_download", fake_download)
    manifest = run(
        data_dir, out_dir, expected_samples=2, expected_features=1,
        expected_axi_cel=1, expected_soc=1,
    )

    assert manifest["audit"]["sample_count"] == 2
    assert manifest["audit"]["feature_count"] == 1
    assert manifest["audit"]["treatment_arm_counts"] == {
        "Axicabtagene Ciloleucel": 1, "Standard of Care Chemotherapy": 1
    }
    assert (data_dir / "processed" / "normalized_expression.csv").is_file()
    assert (data_dir / "processed" / "sample_metadata.csv").is_file()
    assert (data_dir / "processed" / "feature_annotation.csv").is_file()
    assert (out_dir / "gse248835_manifest.json").is_file()
    assert (out_dir / "GSE248835_INTAKE_REPORT.md").is_file()


def test_geo_download_retries_transient_http_404_and_fingerprints_bytes(tmp_path, monkeypatch):
    from urllib.error import HTTPError
    from scripts import ingest_gse248835_tumor_nano as intake

    url = "https://geo.example.test/public-series-matrix.txt.gz"
    destination = tmp_path / "source.gz"
    payload = b"verified-public-test-payload"
    attempts = []

    def fake_urlopen(request, timeout):
        attempts.append(request.full_url)
        if len(attempts) == 1:
            raise HTTPError(request.full_url, 404, "Not Found", hdrs=None, fp=None)
        return io.BytesIO(payload)

    monkeypatch.setattr(intake.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(intake.time, "sleep", lambda _seconds: None)

    result = intake._download(url, destination)

    assert attempts == [url, url]
    assert destination.read_bytes() == payload
    assert result["bytes"] == len(payload)
    assert result["sha256"] == hashlib.sha256(payload).hexdigest()
