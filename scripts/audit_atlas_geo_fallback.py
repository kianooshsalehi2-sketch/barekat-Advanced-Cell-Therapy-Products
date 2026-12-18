#!/usr/bin/env python3
"""Retrieve bounded GEO SOFT sample metadata as fallback for failed ImmunoCAR Atlas pages."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import re
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

MAX_COMPRESSED_BYTES = 5 * 1024 * 1024
MAX_EXPANDED_BYTES = 25 * 1024 * 1024
TIMEOUT_SECONDS = 30
USER_AGENT = "CellForge-GEO-SOFT-fallback-audit/1.0 (+public metadata only)"

GEO_RECORDS: tuple[dict[str, Any], ...] = (
    {
        "accession": "GSE267097",
        "url": "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE267nnn/GSE267097/soft/GSE267097_family.soft.gz",
        "atlas_pages": ["GSE267097_Axi-cel", "GSE267097_Tisa-cel"],
        "note": "The series-level record maps to both Atlas therapy pages; patient outcome features are separately represented in the AmitLab author-derived table already audited by CellForge.",
    },
    {
        "accession": "GSE234261",
        "url": "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE234nnn/GSE234261/soft/GSE234261_family.soft.gz",
        "atlas_pages": ["GSE234261_Cilta-cel", "GSE234261_Ide-cel"],
        "note": "The public GEO accession documents the first sequencing run; it is not the complete later Rade multi-omic dataset.",
    },
    {
        "accession": "GSE274187",
        "url": "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE274nnn/GSE274187/soft/GSE274187_family.soft.gz",
        "atlas_pages": ["GSE274187_Clinical-Trial", "GSE274187_Ide-cel"],
        "note": "SuperSeries; its sample accessions overlap with subseries GSE246342 and GSE274185. Do not sum parent and child sample counts.",
    },
    {
        "accession": "GSE246342",
        "url": "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE246nnn/GSE246342/soft/GSE246342_family.soft.gz",
        "atlas_pages": [],
        "note": "Child subseries of GSE274187; metadata rows are part of the parent series inventory.",
    },
    {
        "accession": "GSE274185",
        "url": "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE274nnn/GSE274185/soft/GSE274185_family.soft.gz",
        "atlas_pages": [],
        "note": "Child subseries of GSE274187; metadata rows are part of the parent series inventory.",
    },
)


def _normalize(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", value.lower())


def bounded_download(url: str) -> tuple[bytes, dict[str, Any]]:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/x-gzip, application/octet-stream;q=0.9, */*;q=0.1",
        },
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        declared = response.headers.get("Content-Length")
        if declared and int(declared) > MAX_COMPRESSED_BYTES:
            raise ValueError(f"Compressed GEO SOFT exceeds {MAX_COMPRESSED_BYTES} bytes")
        payload = response.read(MAX_COMPRESSED_BYTES + 1)
        if len(payload) > MAX_COMPRESSED_BYTES:
            raise ValueError(f"Compressed GEO SOFT exceeds {MAX_COMPRESSED_BYTES} bytes")
        if not payload:
            raise ValueError("Empty GEO SOFT response")
        return payload, {
            "http_status": int(getattr(response, "status", 200)),
            "final_url": response.geturl(),
            "content_type": response.headers.get("Content-Type", ""),
            "compressed_bytes": len(payload),
            "compressed_sha256": hashlib.sha256(payload).hexdigest(),
        }


def bounded_gzip_expand(payload: bytes) -> bytes:
    with gzip.GzipFile(fileobj=io.BytesIO(payload)) as stream:
        expanded = stream.read(MAX_EXPANDED_BYTES + 1)
    if len(expanded) > MAX_EXPANDED_BYTES:
        raise ValueError(f"Expanded GEO SOFT exceeds {MAX_EXPANDED_BYTES} bytes")
    return expanded


def parse_family_soft(text: str) -> dict[str, Any]:
    """Summarize sample annotations without preserving sample IDs or participant values."""
    blocks = re.split(r"(?m)^\^SAMPLE = ", text)[1:]
    field_counts: Counter[str] = Counter()
    safe_value_counts: dict[str, Counter[str]] = {}
    supplementary_file_count = 0
    sample_title_patient_tokens = 0
    unique_sample_ids: set[str] = set()
    safe_characteristic_keys = {
        "timepoint", "tissue", "celltype", "sampletype", "librarytype",
        "disease", "indication", "treatment", "therapy", "product",
    }

    for block in blocks:
        lines = block.splitlines()
        if not lines:
            continue
        sample_id = lines[0].strip()
        if sample_id:
            unique_sample_ids.add(sample_id)
        for line in lines:
            if line.startswith("!Sample_title = "):
                title = line.split("=", 1)[1]
                if re.search(r"\bpatient\s*\d+\b", title, re.IGNORECASE):
                    sample_title_patient_tokens += 1
            elif line.startswith("!Sample_characteristics_ch1 = "):
                value = line.split("=", 1)[1].strip()
                if ":" not in value:
                    continue
                raw_key, raw_value = value.split(":", 1)
                key = " ".join(raw_key.strip().split())
                normalized_key = _normalize(key)
                field_counts[key] += 1
                if normalized_key in safe_characteristic_keys:
                    bucket = safe_value_counts.setdefault(normalized_key, Counter())
                    coarse_value = " ".join(raw_value.strip().split())[:80]
                    if not re.search(r"patient|subject|participant|individual|\b\d{2,}\b", coarse_value, re.I):
                        bucket[coarse_value] += 1
            elif line.startswith("!Sample_supplementary_file"):
                value = line.split("=", 1)[1].strip()
                if value and value.upper() != "NONE":
                    supplementary_file_count += 1

    def matching_fields(pattern: str) -> list[str]:
        return sorted(field for field in field_counts if re.search(pattern, _normalize(field), re.I))

    return {
        "sample_metadata_rows": len(blocks),
        "unique_sample_accessions": len(unique_sample_ids),
        "characteristic_field_occurrences": dict(sorted(field_counts.items())),
        "field_groups": {
            "patient_reference_fields": matching_fields(r"patient|subject|participant|individual"),
            "explicit_patient_id_fields": matching_fields(r"patientid|subjectid|participantid|individualid"),
            "response_or_outcome_fields": matching_fields(r"response|outcome|relapse|progression|survival"),
            "crs_icans_or_toxicity_fields": matching_fields(r"crs|icans|toxicity|neurotox"),
            "antigen_or_surface_marker_fields": matching_fields(r"her2|egfr|pdl1|cd19|cd20|bcma|muc1|cea|surfaceantigen"),
            "hla_or_genotype_fields": matching_fields(r"hla|genotype|allele"),
            "therapy_or_product_fields": matching_fields(r"therapy|cart|construct|product"),
            "timepoint_fields": matching_fields(r"timepoint|timepointfine|visit|infusion|treatmentday"),
        },
        "sample_titles_with_patient_number_token": sample_title_patient_tokens,
        "supplementary_file_references": supplementary_file_count,
        "non_sensitive_category_counts": {
            key: dict(sorted(counter.items()))
            for key, counter in sorted(safe_value_counts.items())
        },
    }


def audit_record(record: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {
        "accession": record["accession"],
        "url": record["url"],
        "atlas_pages": record["atlas_pages"],
        "note": record["note"],
    }
    try:
        compressed, transfer = bounded_download(record["url"])
        expanded = bounded_gzip_expand(compressed)
        expanded_text = expanded.decode("utf-8", errors="replace")
        parsed = parse_family_soft(expanded_text)
        title_match = re.search(r"(?m)^!Series_title = (.*)$", expanded_text)
        result.update(
            status="metadata_retrieved",
            transfer=transfer,
            expanded_bytes=len(expanded),
            expanded_sha256=hashlib.sha256(expanded).hexdigest(),
            series_title=title_match.group(1).strip() if title_match else None,
            parsed=parsed,
        )
    except (OSError, ValueError, urllib.error.URLError, TimeoutError) as exc:
        result.update(status="source_unavailable", error=f"{type(exc).__name__}: {exc}")
    return result


def build_report(results: list[dict[str, Any]]) -> str:
    successes = [item for item in results if item["status"] == "metadata_retrieved"]
    lines = [
        "# P0-02 — GEO fallback audit for ImmunoCAR Atlas HTTP 500 pages",
        "",
        f"Generated: {datetime.now(timezone.utc).isoformat()}",
        "",
        "## Result",
        "",
        f"- GEO SOFT records successfully retrieved: **{len(successes)}/{len(results)}**.",
        "- Only public sample-level annotations and source fingerprints were retained.",
        "- No expression matrix, FASTQ/BAM payload, or raw patient outcome rows were downloaded or committed.",
        "- Parent/child GEO records are deduplicated by sample accession; the GSE274187 parent overlaps GSE246342 and GSE274185.",
        "",
        "## Record-level results",
        "",
        "| GEO accession | HTTP | Sample metadata rows | Supplementary references | Atlas pages mapped |",
        "|---|---:|---:|---:|---|",
    ]
    for item in results:
        parsed = item.get("parsed", {})
        status = item.get("transfer", {}).get("http_status", "—")
        lines.append(
            f"| {item['accession']} | {status} | {parsed.get('sample_metadata_rows', '—')} "
            f"| {parsed.get('supplementary_file_references', '—')} "
            f"| {', '.join(item.get('atlas_pages', [])) or 'GEO subseries'} |"
        )
    lines.extend(["", "## Field coverage", ""])
    for item in successes:
        lines.extend([f"### {item['accession']}", ""])
        for label, fields in item["parsed"]["field_groups"].items():
            lines.append(f"- {label}: {', '.join(fields) if fields else 'not found in sample characteristics'}")
        lines.append("")
    lines.extend([
        "## Interpretation boundary",
        "",
        "A successful GEO SOFT retrieval resolves the Atlas page-availability problem at the public metadata-source level only. It does not by itself provide a harmonized patient-level clinical cohort. Response/outcome and CRS/ICANS fields must be explicitly present, linkable to the correct patient and pre-treatment sample, and supported by assay/protocol provenance before model training or validation.",
        "",
        "The GSE267097 author-derived patient-feature table is a separate, already audited PBMC response research track. It is not the eight-antigen/HLA input matrix required by the legacy CellForge v2 model.",
        "",
        "## Transfer provenance",
        "",
    ])
    for item in successes:
        transfer = item["transfer"]
        lines.append(
            f"- {item['accession']}: {transfer['final_url']}; "
            f"{transfer['compressed_bytes']} compressed bytes; SHA-256 {transfer['compressed_sha256']}; "
            f"expanded SHA-256 {item['expanded_sha256']}."
        )
    lines.extend([
        "",
        "This report is metadata-ingestion evidence, not biological or clinical validation, and it does not close controlled-access dataset permissions.",
        "",
    ])
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=Path("atlas-geo-fallback-evidence"))
    parser.add_argument("--report-path", type=Path, default=Path("docs/P0_02_GEO_FALLBACK_AUDIT.md"))
    parser.add_argument("--min-success", type=int, default=3)
    args = parser.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    results = [audit_record(record) for record in GEO_RECORDS]
    payload = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "scope": "bounded public GEO SOFT sample metadata fallback; no patient-level outcome extraction",
        "successful_records": sum(item["status"] == "metadata_retrieved" for item in results),
        "records": results,
    }
    (args.out_dir / "geo_fallback_audit.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    report = build_report(results)
    args.report_path.parent.mkdir(parents=True, exist_ok=True)
    args.report_path.write_text(report, encoding="utf-8")
    print(report)
    return 0 if payload["successful_records"] >= args.min_success else 1


if __name__ == "__main__":
    raise SystemExit(main())
