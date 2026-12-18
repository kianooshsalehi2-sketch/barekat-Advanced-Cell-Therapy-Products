"""Reproducible, fail-closed intake for public GEO GSE248835 tumor expression data."""
from __future__ import annotations
import argparse
import csv
import gzip
import hashlib
import io
import json
import re
import sys
import urllib.request
from pathlib import Path
from typing import Iterable

SERIES = "GSE248835"
PLATFORM = "GPL33963"
SERIES_MATRIX_URL = "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE248nnn/GSE248835/matrix/GSE248835_series_matrix.txt.gz"
PLATFORM_SOFT_URL = "https://ftp.ncbi.nlm.nih.gov/geo/platforms/GPL33nnn/GPL33963/soft/GPL33963_family.soft.gz"
EXPECTED_SAMPLES, EXPECTED_FEATURES = 256, 817
MAX_PLATFORM_UNCOMPRESSED_BYTES = 50_000_000
EXPECTED_AXI_CEL, EXPECTED_SOC = 134, 122

def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def _download(url: str, destination: Path, max_bytes: int = 50_000_000) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": "CellForge-research-data-intake/1.0"})
    with urllib.request.urlopen(request, timeout=60) as response:
        payload = response.read(max_bytes + 1)
    if not payload or len(payload) > max_bytes:
        raise ValueError(f"Unexpected download size for {url}: {len(payload)} bytes")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(payload)
    return {"url": url, "path": str(destination), "bytes": len(payload), "sha256": _sha256(payload)}

def _rows_from_tsv_text(text: str) -> Iterable[list[str]]:
    return csv.reader(io.StringIO(text), delimiter="\t", quotechar='"')

def parse_series_matrix(path: Path, expected_features: int | None = EXPECTED_FEATURES):
    """Parse GEO sample metadata and its ID_REF-by-sample normalized matrix."""
    with gzip.open(path, "rt", encoding="utf-8", errors="replace", newline="") as stream:
        lines = stream.read().splitlines()
    scalar: dict[str, list[str]] = {}
    characteristics: list[list[str]] = []
    table_start = table_end = None
    for index, line in enumerate(lines):
        if line.startswith("!Sample_"):
            row = next(_rows_from_tsv_text(line))
            if len(row) >= 2:
                if row[0] == "!Sample_characteristics_ch1":
                    characteristics.append(row[1:])
                else:
                    scalar[row[0]] = row[1:]
        elif line == "!series_matrix_table_begin":
            table_start = index + 1
        elif line == "!series_matrix_table_end":
            table_end = index
            break
    accessions = scalar.get("!Sample_geo_accession")
    if not accessions:
        raise ValueError("GEO series matrix is missing !Sample_geo_accession")
    if len(set(accessions)) != len(accessions):
        raise ValueError("Duplicate GSM accessions in GEO sample metadata")
    samples = [{"geo_accession": value} for value in accessions]
    for field, out_key in (("!Sample_title", "title"), ("!Sample_source_name_ch1", "source_name"), ("!Sample_platform_id", "platform_id")):
        values = scalar.get(field, [])
        if len(values) == len(samples):
            for sample, value in zip(samples, values):
                sample[out_key] = value
    for values in characteristics:
        if len(values) != len(samples):
            continue
        for sample, value in zip(samples, values):
            if ":" in value:
                key, item = value.split(":", 1)
                sample[re.sub(r"[^a-z0-9]", "", key.lower())] = item.strip()
    if table_start is None or table_end is None:
        raise ValueError("GEO series matrix has no complete expression table")
    parsed = list(_rows_from_tsv_text("\n".join(lines[table_start:table_end])))
    if len(parsed) < 2:
        raise ValueError("GEO expression table is empty")
    header = parsed[0]
    if len(header) != len(samples) + 1:
        raise ValueError(f"Expression matrix has {len(header)-1} samples but metadata has {len(samples)}")
    if header[0].strip('"') not in {"ID_REF", "ID"} or header[1:] != accessions:
        raise ValueError("Expression-matrix sample order/header does not match GEO metadata")
    features, seen = [], set()
    for row in parsed[1:]:
        if not row:
            continue
        if len(row) != len(header):
            raise ValueError("Malformed row width in GEO expression matrix")
        if row[0] in seen:
            raise ValueError(f"Duplicate expression feature ID: {row[0]}")
        seen.add(row[0])
        features.append((row[0], row[1:]))
    if expected_features is not None and len(features) != expected_features:
        raise ValueError(f"Expected {expected_features} features, observed {len(features)}")
    return samples, features

def parse_platform_soft(path: Path) -> list[dict[str, str]]:
    text = path.read_text(encoding="utf-8", errors="replace")
    if "!platform_table_begin" not in text or "!platform_table_end" not in text:
        raise ValueError("GPL33963 SOFT file has no platform annotation table")
    table = text.split("!platform_table_begin", 1)[1].split("!platform_table_end", 1)[0].strip()
    rows = list(_rows_from_tsv_text(table))
    if len(rows) < 2:
        raise ValueError("GPL33963 platform annotation table is empty")
    header = rows[0]
    result = []
    malformed_rows = []
    for row_number, row in enumerate(rows[1:], start=2):
        if not row or not any(cell.strip() for cell in row):
            continue
        if len(row) == len(header) - 1:
            # GEO SOFT occasionally omits the final empty TSV cell instead of
            # serializing its trailing tab. Padding that last annotation field
            # is unambiguous: empty interior cells remain explicit tab fields.
            row = [*row, ""]
        elif len(row) != len(header):
            malformed_rows.append((row_number, len(row)))
            continue
        result.append(dict(zip(header, row)))

    if malformed_rows:
        examples = ", ".join(
            f"row {row_number}: {field_count} fields"
            for row_number, field_count in malformed_rows[:5]
        )
        raise ValueError(
            f"GPL33963 platform table has malformed rows "
            f"(expected {len(header)} fields): {examples}"
        )
    if len(result) != EXPECTED_FEATURES:
        raise ValueError(
            f"Expected {EXPECTED_FEATURES} platform annotations, observed {len(result)}"
        )
    return result

def _numeric_or_missing(value: str) -> float | None:
    raw = value.strip().strip('"')
    if raw.lower() in {"", "na", "nan", "missing", "null", "n/a"}:
        return None
    number = float(raw)
    if not (-float("inf") < number < float("inf")):
        return None
    return number

def audit_cohort(samples, features, expected_samples=EXPECTED_SAMPLES, expected_features=EXPECTED_FEATURES):
    if len(samples) != expected_samples:
        raise ValueError(f"Expected {expected_samples} samples, observed {len(samples)}")
    if len(features) != expected_features:
        raise ValueError(f"Expected {expected_features} features, observed {len(features)}")
    arms: dict[str, int] = {}
    missing_core = []
    for sample in samples:
        arm = sample.get("treatmentarm", "").strip()
        arms[arm] = arms.get(arm, 0) + 1
        if not arm or not sample.get("visit", "").strip():
            missing_core.append(sample["geo_accession"])
    if missing_core:
        raise ValueError(f"Missing treatment-arm or visit metadata for {len(missing_core)} samples")
    axi = sum(1 for s in samples if s.get("treatmentarm", "").lower() == "axicabtagene ciloleucel")
    soc = sum(1 for s in samples if s.get("treatmentarm", "").lower() == "standard of care chemotherapy")
    if axi != EXPECTED_AXI_CEL or soc != EXPECTED_SOC:
        raise ValueError(f"Unexpected treatment-arm counts: axi-cel={axi}, SOC={soc}")
    numeric_cells = missing_cells = 0
    for _feature_id, values in features:
        for value in values:
            try:
                parsed = _numeric_or_missing(value)
            except ValueError as exc:
                raise ValueError("Non-numeric value in normalized expression matrix") from exc
            if parsed is None:
                missing_cells += 1
            else:
                numeric_cells += 1
    endpoint_keys = {
        "event_free_survival_months": ("eventfreesurvivalmonths", True),
        "event_free_survival_event": ("eventfreesurvivalevent", True),
        "duration_of_response_months": ("durationofresponsemonths", True),
        "duration_of_response_event": ("durationofresponseevent", True),
        "grade3_crs": ("grade3crs", False),
        "grade3_ne": ("grade3ne", False),
    }
    endpoint_missing = {}
    for output_key, (input_key, numeric) in endpoint_keys.items():
        endpoint_missing[output_key] = sum(
            1 for sample in samples
            if (_numeric_or_missing(sample.get(input_key, "")) is None if numeric else not sample.get(input_key, "").strip())
        )
    return {
        "accession": SERIES, "platform": PLATFORM, "status": "downloaded_and_structurally_audited",
        "sample_count": len(samples), "unique_sample_count": len({s["geo_accession"] for s in samples}),
        "feature_count": len(features), "treatment_arm_counts": arms, "axi_cel_samples": axi, "standard_of_care_samples": soc,
        "expression_numeric_cells": numeric_cells, "expression_missing_cells": missing_cells,
        "endpoint_missing_counts_all_samples": endpoint_missing,
        "analysis_policy": "Use axi-cel arm only for CAR-T analyses; do not pool SOC; preserve EFS as time-to-event data.",
        "compatibility": {
            "direct_surface_antigen_percentages": False, "direct_hla_genotype_or_dosage": False,
            "cellforge_v2_feature_schema_compatible": False, "orthogonal_pretreatment_tumor_transcriptomic_track": True,
        },
        "clinical_use_allowed": False, "production_model_promotion_allowed": False,
        "model_training_performed": False, "clinical_validation_claim_allowed": False,
    }

def _write_csv(path: Path, header: list[str], rows: Iterable[list[str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(header)
        writer.writerows(rows)

def run(data_dir: Path, out_dir: Path) -> dict:
    raw_dir = data_dir / "raw"
    matrix_path = raw_dir / "GSE248835_series_matrix.txt.gz"
    platform_gzip_path = raw_dir / "GPL33963_family.soft.gz"
    platform_path = raw_dir / "GPL33963_family.soft"
    downloads = [
        _download(SERIES_MATRIX_URL, matrix_path),
        _download(PLATFORM_SOFT_URL, platform_gzip_path),
    ]
    try:
        with gzip.open(platform_gzip_path, "rb") as archive:
            platform_payload = archive.read(MAX_PLATFORM_UNCOMPRESSED_BYTES + 1)
        if len(platform_payload) > MAX_PLATFORM_UNCOMPRESSED_BYTES:
            raise ValueError("Official GPL33963 platform archive exceeds the decompressed size limit")
        platform_path.write_bytes(platform_payload)
    except (OSError, EOFError) as exc:
        raise ValueError("Official GPL33963 platform archive is not a valid gzip file") from exc
    samples, features = parse_series_matrix(matrix_path)
    platform_rows = parse_platform_soft(platform_path)
    matrix_ids = [feature_id for feature_id, _ in features]
    platform_by_id = {row.get("ID", ""): row for row in platform_rows}
    if set(matrix_ids) != set(platform_by_id):
        raise ValueError("Expression feature IDs and GPL33963 annotation IDs do not match")
    audit = audit_cohort(samples, features)
    expression_path = data_dir / "processed" / "normalized_expression.csv"
    _write_csv(expression_path, ["feature_id", *[s["geo_accession"] for s in samples]],
               ([feature_id, *values] for feature_id, values in features))
    metadata_fields = sorted({key for sample in samples for key in sample})
    metadata_path = data_dir / "processed" / "sample_metadata.csv"
    _write_csv(metadata_path, metadata_fields, ([s.get(k, "") for k in metadata_fields] for s in samples))
    platform_fields = list(platform_rows[0].keys())
    feature_path = data_dir / "processed" / "feature_annotation.csv"
    _write_csv(feature_path, platform_fields, ([r.get(k, "") for k in platform_fields] for r in platform_rows))
    manifest = {
        "schema_version": 1, "accession": SERIES, "platform": PLATFORM, "data_dir": str(data_dir),
        "downloads": downloads,
        "processed_files": [
            {"path": str(path), "bytes": path.stat().st_size, "sha256": _sha256(path.read_bytes())}
            for path in (expression_path, metadata_path, feature_path)
        ],
        "rights": {
            "geo_status": "public", "geo_platform_distribution": "custom-commercial",
            "redistribution_decision": "not committed to Git; source terms require review",
            "use_boundary": "research intake only; not a clinical data license or approval",
        },
        "audit": audit,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "gse248835_manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    report = [
        "# GSE248835 — pretreatment tumor NanoString intake", "",
        f"- Samples: {audit['sample_count']} (axi-cel {audit['axi_cel_samples']}; SOC {audit['standard_of_care_samples']})",
        f"- Features: {audit['feature_count']}", "- Structural audit: PASS",
        "- Direct CellForge v2 schema compatibility: NO", "- Clinical use / production promotion: NOT ALLOWED",
        "- Runtime data path: data/real/GSE248835/{raw,processed}",
        "- Raw files are not committed because redistribution terms require review.", "",
        "This is an orthogonal pretreatment tumor-transcriptomic research track. Do not convert",
        "its RNA expression into surface-protein percentages or HLA genotype/dosage values.",
        "Analyze the axi-cel arm separately and retain EFS as time-to-event data.", "", "## Source fingerprints", "",
    ]
    report.extend(f"- {x['path']} — {x['bytes']} bytes; SHA-256 {x['sha256']}" for x in downloads)
    (out_dir / "GSE248835_INTAKE_REPORT.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    return manifest

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path("data/real/GSE248835"))
    parser.add_argument("--out-dir", type=Path, default=Path("gse248835-evidence"))
    args = parser.parse_args()
    manifest = run(args.data_dir, args.out_dir)
    print(json.dumps(manifest["audit"], indent=2, sort_keys=True))
    return 0

if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"GSE248835 intake failed closed: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise
