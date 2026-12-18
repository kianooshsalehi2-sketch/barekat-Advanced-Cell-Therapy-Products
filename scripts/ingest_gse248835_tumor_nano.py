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
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Iterable

SERIES = "GSE248835"
PLATFORM = "GPL33963"
SERIES_SOFT_URL = "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE248nnn/GSE248835/soft/GSE248835_family.soft.gz"
PLATFORM_SOFT_URL = "https://ftp.ncbi.nlm.nih.gov/geo/platforms/GPL33nnn/GPL33963/soft/GPL33963_family.soft.gz"
SERIES_MATRIX_URL = "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE248nnn/GSE248835/matrix/GSE248835_series_matrix.txt.gz"
EXPECTED_SAMPLES, EXPECTED_FEATURES = 256, 817
EXPECTED_AXI_CEL, EXPECTED_SOC = 134, 122

def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def _download(url: str, destination: Path, max_bytes: int = 50_000_000) -> dict:
    """Download a public GEO source with bounded retries for transient FTP/HTTP failures."""
    request = urllib.request.Request(url, headers={"User-Agent": "CellForge-research-data-intake/1.0"})
    payload = b""
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                payload = response.read(max_bytes + 1)
            break
        except urllib.error.HTTPError as exc:
            if exc.code not in {404, 429, 500, 502, 503, 504} or attempt == 3:
                raise RuntimeError(f"GEO download failed for {url}: HTTP {exc.code}") from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            if attempt == 3:
                reason = getattr(exc, "reason", str(exc))
                raise RuntimeError(f"GEO download failed for {url}: {reason}") from exc
        time.sleep(min(2 ** attempt, 8))
    if not payload or len(payload) > max_bytes:
        raise ValueError(f"Unexpected download size for {url}: {len(payload)} bytes")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(payload)
    return {"url": url, "path": str(destination), "bytes": len(payload), "sha256": _sha256(payload)}

def _rows_from_tsv_text(text: str) -> Iterable[list[str]]:
    return csv.reader(io.StringIO(text), delimiter="\t", quotechar='"')

def parse_series_soft(path: Path, expected_features: int | None = EXPECTED_FEATURES):
    """Parse GEO family SOFT sample blocks into metadata and a normalized feature matrix."""
    with gzip.open(path, "rt", encoding="utf-8", errors="replace", newline="") as stream:
        lines = stream.read().splitlines()
    blocks, current = [], None
    for line in lines:
        if line.startswith("!Sample_geo_accession ="):
            if current is not None:
                blocks.append(current)
            current = {"metadata": {}, "table": []}
        if current is None:
            continue
        if line == "!Sample_table_begin":
            current["in_table"] = True
            continue
        if line == "!Sample_table_end":
            current["in_table"] = False
            continue
        if current.get("in_table"):
            row = next(_rows_from_tsv_text(line))
            if row:
                current["table"].append(row)
        elif line.startswith("!Sample_") and " = " in line:
            key, value = line.split(" = ", 1)
            key = key[len("!Sample_"):]
            value = value.strip().strip('"')
            current["metadata"].setdefault(key, []).append(value)
    if current is not None:
        blocks.append(current)
    if not blocks:
        raise ValueError("GEO family SOFT contains no sample blocks")
    samples, tables = [], []
    for block in blocks:
        meta = block["metadata"]
        accession = (meta.get("geo_accession") or [""])[0].strip()
        if not accession:
            raise ValueError("SOFT sample block missing GEO accession")
        sample = {"geo_accession": accession}
        for key in ("title", "source_name_ch1", "platform_id"):
            vals = meta.get(key, [])
            if vals:
                sample[{"source_name_ch1":"source_name","platform_id":"platform_id"}.get(key,key)] = vals[0]
        for values in meta.get("characteristics_ch1", []):
            if ":" in values:
                key, value = values.split(":", 1)
                normalized = re.sub(r"[^a-z0-9]", "", key.lower())
                sample[normalized] = value.strip()
        for key, vals in meta.items():
            normalized = re.sub(r"[^a-z0-9]", "", key.lower())
            if normalized in {"treatmentarm","visit","eventfreesurvivalmonths","eventfreesurvivalevent","durationofresponsemonths","durationofresponseevent","grade3crs","grade3ne"} and vals:
                sample[normalized] = vals[0].strip()
        table = block["table"]
        if len(table) < 2:
            raise ValueError(f"SOFT data table missing/empty for {accession}")
        if table[0][0].strip('"') not in {"ID_REF","ID"} or len(table[0]) < 2:
            raise ValueError(f"Unexpected SOFT table header for {accession}: {table[0]}")
        rowmap = {}
        for row in table[1:]:
            if len(row) != 2:
                raise ValueError(f"Malformed SOFT data row for {accession}")
            if row[0] in rowmap:
                raise ValueError(f"Duplicate feature {row[0]} in {accession}")
            rowmap[row[0]] = row[1]
        samples.append(sample)
        tables.append(rowmap)
    accessions = [sample["geo_accession"] for sample in samples]
    if len(set(accessions)) != len(accessions):
        raise ValueError("Duplicate GSM accessions in GEO family SOFT")
    feature_ids = list(tables[0])
    if any(set(table) != set(feature_ids) for table in tables[1:]):
        raise ValueError("SOFT sample feature sets do not match")
    features = [(fid, [table[fid] for table in tables]) for fid in feature_ids]
    if expected_features is not None and len(features) != expected_features:
        raise ValueError(f"Expected {expected_features} features, observed {len(features)}")
    return samples, features

def parse_series_matrix(path: Path, expected_features: int | None = EXPECTED_FEATURES):
    """Parse legacy GEO series-matrix fixtures; production intake uses family SOFT."""
    with gzip.open(path, "rt", encoding="utf-8", errors="replace", newline="") as stream:
        lines = stream.read().splitlines()
    metadata_rows = {}
    table_lines = []
    in_table = False
    for line in lines:
        if line == "!series_matrix_table_begin":
            in_table = True
            continue
        if line == "!series_matrix_table_end":
            in_table = False
            continue
        if in_table:
            table_lines.append(line)
        elif line.startswith("!Sample_"):
            cells = next(_rows_from_tsv_text(line))
            if len(cells) >= 2:
                metadata_rows.setdefault(cells[0], []).append(cells[1:])
    accessions = (metadata_rows.get("!Sample_geo_accession") or [[]])[0]
    if not accessions:
        raise ValueError("Series matrix missing sample accessions")
    samples = [{"geo_accession": accession.strip().strip('"')} for accession in accessions]
    sample_ids = [sample["geo_accession"] for sample in samples]
    if any(not accession for accession in sample_ids) or len(set(sample_ids)) != len(sample_ids):
        raise ValueError("Series matrix contains blank or duplicate sample accessions")
    for key, rows in metadata_rows.items():
        normalized_key = key[len("!Sample_"):]
        values_list = rows
        for row_idx, values in enumerate(values_list):
            if len(values) != len(samples):
                raise ValueError(f"metadata has {len(values)} values for {len(samples)} samples")
            for sample, value in zip(samples, values):
                val = value.strip().strip('"')
                if normalized_key == "characteristics_ch1" and ":" in val:
                    characteristic, characteristic_value = val.split(":", 1)
                    sample[re.sub(r"[^a-z0-9]", "", characteristic.lower())] = characteristic_value.strip()
                else:
                    sample[re.sub(r"[^a-z0-9]", "", normalized_key.lower())] = val
    table = list(_rows_from_tsv_text("\n".join(table_lines)))
    if len(table) < 2:
        raise ValueError("Series matrix expression table is empty")
    header = table[0]
    if header[0].strip('"') not in {"ID_REF", "ID"} or len(header) != len(samples) + 1:
        raise ValueError("Expression table columns do not align with sample metadata")
    features = []
    feature_ids = set()
    for row in table[1:]:
        if len(row) != len(header):
            raise ValueError("Malformed expression table row")
        feature_id = row[0].strip('"')
        if not feature_id or feature_id in feature_ids:
            raise ValueError("Series matrix contains blank or duplicate feature IDs")
        feature_ids.add(feature_id)
        features.append((feature_id, [value.strip('"') for value in row[1:]]))
    if expected_features is not None and len(features) != expected_features:
        raise ValueError(f"Expected {expected_features} features, observed {len(features)}")
    return samples, features


def parse_platform_soft(path: Path, expected_features: int | None = EXPECTED_FEATURES) -> list[dict[str, str]]:
    with gzip.open(path, "rt", encoding="utf-8", errors="replace") as stream:
        text = stream.read()
    if "!platform_table_begin" not in text or "!platform_table_end" not in text:
        raise ValueError("GPL33963 SOFT file has no platform annotation table")
    table = text.split("!platform_table_begin", 1)[1].split("!platform_table_end", 1)[0].strip()
    rows = list(_rows_from_tsv_text(table))
    if len(rows) < 2:
        raise ValueError("GPL33963 platform annotation table is empty")
    header = rows[0]
    result = []
    for row in rows[1:]:
        # GEO SOFT permits omitted trailing empty annotation cells; pad only those.
        if len(row) > len(header):
            raise ValueError("GPL33963 annotation row has more cells than its header")
        if not row or not row[0].strip():
            continue
        padded = row + [""] * (len(header) - len(row))
        result.append(dict(zip(header, padded)))
    identifiers = [row.get("ID", "").strip() for row in result]
    if len(set(identifiers)) != len(identifiers) or any(not value for value in identifiers):
        raise ValueError("GPL33963 annotation contains duplicate or blank feature IDs")
    if expected_features is not None and len(result) != expected_features:
        raise ValueError(f"Expected {expected_features} platform annotations, observed {len(result)}")
    return result

def _numeric_or_missing(value: str) -> float | None:
    raw = value.strip().strip('"')
    if raw.lower() in {"", "na", "nan", "missing", "null", "n/a"}:
        return None
    number = float(raw)
    if not (-float("inf") < number < float("inf")):
        return None
    return number

def audit_cohort(samples, features, expected_samples=EXPECTED_SAMPLES, expected_features=EXPECTED_FEATURES,
                 expected_axi_cel=EXPECTED_AXI_CEL, expected_soc=EXPECTED_SOC):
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
    if axi != expected_axi_cel or soc != expected_soc:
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

def run(data_dir: Path, out_dir: Path, expected_samples: int = EXPECTED_SAMPLES,
        expected_features: int = EXPECTED_FEATURES, expected_axi_cel: int = EXPECTED_AXI_CEL,
        expected_soc: int = EXPECTED_SOC) -> dict:
    """Download and audit the GEO Series Matrix, with a single shared matrix for all samples."""
    raw_dir = data_dir / "raw"
    matrix_path = raw_dir / "GSE248835_series_matrix.txt.gz"
    platform_path = raw_dir / "GPL33963_family.soft.gz"
    downloads = [_download(SERIES_MATRIX_URL, matrix_path), _download(PLATFORM_SOFT_URL, platform_path)]
    samples, features = parse_series_matrix(matrix_path, expected_features=expected_features)
    platform_rows = parse_platform_soft(platform_path, expected_features=expected_features)
    matrix_ids = [feature_id for feature_id, _ in features]
    if len(set(matrix_ids)) != len(matrix_ids):
        raise ValueError("Expression matrix contains duplicate feature IDs")
    platform_by_id = {row.get("ID", ""): row for row in platform_rows}
    if set(matrix_ids) != set(platform_by_id):
        raise ValueError("Expression feature IDs and GPL33963 annotation IDs do not match")
    audit = audit_cohort(samples, features, expected_samples=expected_samples,
                         expected_features=expected_features, expected_axi_cel=expected_axi_cel,
                         expected_soc=expected_soc)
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
