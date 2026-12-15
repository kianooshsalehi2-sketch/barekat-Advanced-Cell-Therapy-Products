#!/usr/bin/env python3
"""Audit the public BioSample metadata for the Haematologica 2026 CAR-T plasma-miRNA study.

This intentionally stages a minimal, pseudonymized metadata manifest only. It does not
download raw reads or create a model matrix while 61 SRA patient codes remain
unreconciled to the 53-patient clinical analysis cohort reported in the paper.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

FIRST_BIOSAMPLE = 39307284
LAST_BIOSAMPLE = 39307344
PUBLISHED_PATIENT_COUNT = 53
BIOPROJECT = "PRJNA1062594"
PUBLICATION_DOI = "10.3324/haematol.2025.300294"
EUTILS_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
OUTPUT_DIR = Path("data/real/Haematologica2026_miRNA")
MANIFEST_PATH = OUTPUT_DIR / "biosample_manifest.tsv"
AUDIT_PATH = OUTPUT_DIR / "biosample_audit.json"

MANIFEST_FIELDS = [
    "biosample_accession",
    "sample_name",
    "sra_sample_accession",
    "patient_code",
    "specimen",
    "disease",
]


def _attribute_map(sample: ET.Element) -> dict[str, str]:
    values: dict[str, str] = {}
    for node in sample.findall(".//Attribute"):
        name = (node.attrib.get("attribute_name") or node.attrib.get("harmonized_name") or "").strip()
        value = (node.text or "").strip()
        if name and value:
            values[name.lower()] = value
    return values


def parse_biosample_xml(xml_bytes: bytes) -> list[dict[str, str]]:
    """Extract only pseudonymous identifiers and fields needed for source reconciliation."""
    root = ET.fromstring(xml_bytes)
    records: list[dict[str, str]] = []
    for sample in root.findall(".//BioSample"):
        accession = (sample.attrib.get("accession") or "").strip()
        ids = [(node.attrib, (node.text or "").strip()) for node in sample.findall(".//Id")]
        sample_name = next((value for _, value in ids if re.fullmatch(r"LNHC\d{2}", value)), "")
        sra_accession = next((value for _, value in ids if re.fullmatch(r"SRS\d+", value)), "")
        attrs = _attribute_map(sample)
        isolate = attrs.get("isolate", "")
        patient_match = re.search(r"\b(\d{3})\s*$", isolate)
        patient_code = patient_match.group(1) if patient_match else ""
        specimen = attrs.get("tissue", "").strip().lower()
        disease = attrs.get("disease", "").strip().upper()

        if not all([accession, sample_name, sra_accession, patient_code]):
            raise ValueError(
                "BioSample record is missing a required pseudonymous identifier: "
                f"accession={accession!r}, sample={sample_name!r}, "
                f"sra={sra_accession!r}, patient_code={patient_code!r}."
            )
        records.append(
            {
                "biosample_accession": accession,
                "sample_name": sample_name,
                "sra_sample_accession": sra_accession,
                "patient_code": patient_code,
                "specimen": specimen,
                "disease": disease,
            }
        )
    return records


def audit_records(
    records: list[dict[str, str]],
    *,
    published_patient_count: int = PUBLISHED_PATIENT_COUNT,
) -> dict[str, Any]:
    if not records:
        raise ValueError("No BioSample records were parsed.")
    for field in ("biosample_accession", "sample_name", "sra_sample_accession", "patient_code"):
        values = [record[field] for record in records]
        if len(values) != len(set(values)):
            raise ValueError(f"BioSample manifest contains duplicate {field} values.")

    specimens = Counter(record["specimen"] or "missing" for record in records)
    diseases = Counter(record["disease"] or "missing" for record in records)
    patient_codes = sorted({record["patient_code"] for record in records})
    biosample_count = len(records)
    unique_patient_count = len(patient_codes)
    discrepancy = unique_patient_count - published_patient_count

    return {
        "source": "NCBI BioSample E-utilities efetch",
        "bioproject": BIOPROJECT,
        "publication_doi": PUBLICATION_DOI,
        "biosample_accession_range": f"SAMN{FIRST_BIOSAMPLE}-SAMN{LAST_BIOSAMPLE}",
        "biosample_record_count": biosample_count,
        "unique_biosample_count": len({r["biosample_accession"] for r in records}),
        "unique_sample_name_count": len({r["sample_name"] for r in records}),
        "unique_sra_sample_accession_count": len({r["sra_sample_accession"] for r in records}),
        "unique_pseudonymous_patient_code_count": unique_patient_count,
        "patient_code_range": [patient_codes[0], patient_codes[-1]],
        "published_clinical_patient_count": published_patient_count,
        "unreconciled_patient_code_count": discrepancy,
        "exact_unreconciled_codes_identified": False,
        "specimen_counts": dict(sorted(specimens.items())),
        "disease_counts": dict(sorted(diseases.items())),
        "clinical_cohort_reconciliation": "blocked_61_unique_sra_patient_codes_vs_53_published_patients",
        "expression_matrix_available_from_supplements": False,
        "raw_sra_reads_downloaded": False,
        "model_training_eligible": False,
        "clinical_use": False,
        "privacy_minimization": {
            "included": ["pseudonymous IDs", "specimen type", "disease label"],
            "excluded": ["contact details", "street address", "exact collection date", "age", "sex"],
        },
        "notes": [
            "The SRA BioSample range contains 61 unique sample names, SRA sample accessions and pseudonymous patient codes.",
            "The publication reports a 53-patient clinical analysis cohort; the eight-record discrepancy is unresolved.",
            "Do not assume the eight unmatched records are technical replicates or controls; no patient-level inclusion crosswalk is available.",
            "The supplementary tables report patient characteristics and differential miRNA results, not a patient-level expression matrix.",
            "Keep this plasma small-RNA/miRNA dataset separate from mRNA cfRNA cohorts such as GSE325315.",
        ],
    }


def download_biosample_xml() -> bytes:
    ids = ",".join(f"SAMN{number}" for number in range(FIRST_BIOSAMPLE, LAST_BIOSAMPLE + 1))
    query = urlencode({"db": "biosample", "id": ids, "retmode": "xml"})
    request = Request(
        f"{EUTILS_URL}?{query}",
        headers={"User-Agent": "CellForge-Research-Data-Intake/1.0"},
    )
    with urlopen(request, timeout=90) as response:
        xml_bytes = response.read()
    if b"<BioSampleSet" not in xml_bytes:
        raise ValueError("NCBI E-utilities response does not contain a BioSampleSet.")
    return xml_bytes


def write_outputs(xml_bytes: bytes, output_dir: Path = OUTPUT_DIR) -> dict[str, Any]:
    records = parse_biosample_xml(xml_bytes)
    expected_count = LAST_BIOSAMPLE - FIRST_BIOSAMPLE + 1
    if len(records) != expected_count:
        raise ValueError(
            f"Expected {expected_count} BioSample records; parsed {len(records)}."
        )
    audit = audit_records(records)
    if audit["unique_pseudonymous_patient_code_count"] != expected_count:
        raise ValueError("SRA BioSample patient-code reconciliation is not one-to-one.")
    if audit["specimen_counts"] != {"plasma": expected_count}:
        raise ValueError(f"Unexpected specimen composition: {audit['specimen_counts']}.")

    output_dir.mkdir(parents=True, exist_ok=True)
    with (output_dir / MANIFEST_PATH.name).open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=MANIFEST_FIELDS, delimiter="\t")
        writer.writeheader()
        writer.writerows(records)

    audit["raw_biosample_xml_sha256"] = hashlib.sha256(xml_bytes).hexdigest()
    audit["manifest_sha256"] = hashlib.sha256(
        (output_dir / MANIFEST_PATH.name).read_bytes()
    ).hexdigest()
    audit["retrieved_at_utc"] = datetime.now(timezone.utc).isoformat()
    (output_dir / AUDIT_PATH.name).write_text(
        json.dumps(audit, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return audit


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    args = parser.parse_args()
    xml_bytes = download_biosample_xml()
    audit = write_outputs(xml_bytes, args.output_dir)
    print(json.dumps(audit, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
