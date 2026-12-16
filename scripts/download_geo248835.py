#!/usr/bin/env python3
"""Download and audit the public ZUMA-7 GSE248835 tumor NanoString cohort.

This is a sample-level, orthogonal research reference. It is not a cfRNA
classifier validation set and does not authorize toxicity prediction.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import urllib.request

from barekat_cell_therapy.core.network import open_public_https
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
ACCESSION = "GSE248835"
SOURCE_COMMIT_CONTEXT = "GEO public record; accessed by the CI workflow"
SERIES_MATRIX_URL = (
    "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE248nnn/GSE248835/"
    "matrix/GSE248835_series_matrix.txt.gz"
)
NORMALIZED_MATRIX_URL = (
    "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE248nnn/GSE248835/"
    "suppl/GSE248835_Normalized_data.csv.gz"
)
EXPECTED_ARM_COUNTS = {
    "Axicabtagene Ciloleucel": 134,
    "Standard of Care Chemotherapy": 122,
}
EXPECTED_TOXICITY_COUNTS = {
    "Axicabtagene Ciloleucel": {"grade3_crs": {"Y": 11, "N": 123}, "grade3_ne": {"Y": 26, "N": 108}},
    "Standard of Care Chemotherapy": {"grade3_crs": {"Y": 0, "N": 122}, "grade3_ne": {"Y": 1, "N": 121}},
}
REQUIRED_FIELDS = (
    "visit",
    "treatment arm",
    "event.free.survival.months",
    "event.free.survival.event",
    "grade3_crs",
    "grade3_ne",
    "ongoing.response",
)
MANIFEST_FIELDS = (
    "gsm_accession",
    "sample_title",
    "visit",
    "treatment_arm",
    "baseline_tumor_burden_spd",
    "cell_of_origin",
    "ongoing_2grps",
    "ongoing_response",
    "duration_of_response_months",
    "duration_of_response_event",
    "event_free_survival_months",
    "event_free_survival_event",
    "histologically_proven_dlbcl_group",
    "grade3_ne",
    "grade3_crs",
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download_file(url: str, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "CellForge-Research-Data-Intake/1.0"},
    )
    temporary = destination.with_suffix(destination.suffix + ".part")
    try:
        with open_public_https(request, timeout=180) as response:
            with temporary.open("wb") as handle:
                while chunk := response.read(1024 * 1024):
                    handle.write(chunk)
        with gzip.open(temporary, "rb") as compressed:
            compressed.read(1)
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)


def parse_series_matrix(path: Path) -> list[dict[str, str]]:
    """Parse GEO GSM/title and repeated characteristics rows into sample records."""
    gsm_ids: list[str] = []
    titles: list[str] = []
    characteristics: dict[str, list[str]] = defaultdict(list)
    with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as handle:
        for line in handle:
            if line.startswith("!Sample_geo_accession\t"):
                values = next(csv.reader([line], delimiter="\t"))
                gsm_ids = [value.strip() for value in values[1:]]
            elif line.startswith("!Sample_title\t"):
                values = next(csv.reader([line], delimiter="\t"))
                titles = [value.strip() for value in values[1:]]
            elif line.startswith("!Sample_characteristics_ch1\t"):
                values = next(csv.reader([line], delimiter="\t"))
                sample_values = [value.strip() for value in values[1:]]
                if not sample_values:
                    continue
                key, separator, _ = sample_values[0].partition(":")
                if not separator:
                    raise ValueError(
                        "A GSE248835 sample characteristic does not contain a key/value separator."
                    )
                normalized_key = key.strip().lower()
                if normalized_key in characteristics:
                    raise ValueError(
                        f"Duplicate GSE248835 characteristic field: {normalized_key}"
                    )
                parsed_values = []
                for value in sample_values:
                    value_key, value_separator, value_text = value.partition(":")
                    if not value_separator or value_key.strip().lower() != normalized_key:
                        raise ValueError(
                            f"Inconsistent values in GSE248835 field {normalized_key!r}."
                        )
                    parsed_values.append(value_text.strip())
                characteristics[normalized_key] = parsed_values

    if not gsm_ids or not titles or len(gsm_ids) != len(titles):
        raise ValueError("GSE248835 GEO accessions and sample titles are missing or misaligned.")
    if len(gsm_ids) != len(set(gsm_ids)) or len(titles) != len(set(titles)):
        raise ValueError("GSE248835 contains duplicate GEO accessions or sample titles.")
    for field in REQUIRED_FIELDS:
        if field not in characteristics:
            raise ValueError(f"GSE248835 is missing required sample field: {field}")
        if len(characteristics[field]) != len(gsm_ids):
            raise ValueError(
                f"GSE248835 field {field!r} does not contain one value per GSM sample."
            )
    if any(len(values) != len(gsm_ids) for values in characteristics.values()):
        raise ValueError("GSE248835 sample characteristic rows have inconsistent lengths.")

    records: list[dict[str, str]] = []
    for index, (gsm, title) in enumerate(zip(gsm_ids, titles, strict=True)):
        record = {
            "gsm_accession": gsm,
            "sample_title": title,
        }
        for field, values in characteristics.items():
            record[field] = values[index]
        records.append(record)
    return records


def validate_cohort_metadata(records: list[dict[str, str]]) -> dict[str, Any]:
    if len(records) != 256:
        raise ValueError(f"Expected 256 GSE248835 sample records; found {len(records)}.")
    arm_counts = Counter(record["treatment arm"] for record in records)
    if dict(arm_counts) != EXPECTED_ARM_COUNTS:
        raise ValueError(
            f"GSE248835 treatment-arm counts changed: {dict(arm_counts)}"
        )

    by_arm: dict[str, dict[str, Any]] = {}
    for arm in EXPECTED_ARM_COUNTS:
        subset = [record for record in records if record["treatment arm"] == arm]
        summary: dict[str, Any] = {"n": len(subset)}
        for field in ("grade3_crs", "grade3_ne"):
            counts = dict(Counter(record[field] for record in subset))
            expected = EXPECTED_TOXICITY_COUNTS[arm][field]
            normalized_counts = {label: counts.get(label, 0) for label in expected}
            unexpected_labels = set(counts) - set(expected)
            if normalized_counts != expected or unexpected_labels:
                raise ValueError(
                    f"GSE248835 {field} counts for {arm} changed: {counts}; expected {expected}."
                )
            summary[field] = counts
        efs_events = Counter(record["event.free.survival.event"] for record in subset)
        if set(efs_events) != {"0", "1"}:
            raise ValueError(f"GSE248835 EFS event field is not binary for {arm}.")
        for record in subset:
            try:
                time_value = float(record["event.free.survival.months"])
            except ValueError as exc:
                raise ValueError("GSE248835 EFS time contains a non-numeric value.") from exc
            if not math.isfinite(time_value) or time_value <= 0:
                raise ValueError("GSE248835 EFS time must be finite and positive.")
        summary["event_free_survival_event"] = dict(sorted(efs_events.items()))
        summary["event_free_survival_time_unit"] = "months"
        by_arm[arm] = summary

    missing_counts = {
        field: sum(
            not record.get(field, "").strip()
            or record.get(field, "").strip().lower() in {"na", "null"}
            for record in records
        )
        for field in sorted({key for record in records for key in record})
        if field not in {"gsm_accession", "sample_title"}
    }
    return {
        "sample_count": len(records),
        "unique_gsm_count": len({record["gsm_accession"] for record in records}),
        "unique_sample_title_count": len({record["sample_title"] for record in records}),
        "treatment_arm_counts": dict(sorted(arm_counts.items())),
        "by_arm": by_arm,
        "missing_value_counts": missing_counts,
        "sample_unit": (
            "GEO biospecimen/sample record; no direct patient-identifier crosswalk is supplied."
        ),
    }


def audit_normalized_matrix(
    path: Path,
    expected_sample_titles: list[str],
    expected_feature_count: int | None = 817,
    expected_sample_count: int | None = 256,
) -> dict[str, Any]:
    frame = pd.read_csv(path, compression="gzip", index_col=0)
    feature_ids = frame.index.astype(str).str.strip().tolist()
    sample_titles = frame.columns.astype(str).str.strip().tolist()
    if expected_feature_count is not None and len(feature_ids) != expected_feature_count:
        raise ValueError(
            f"Expected {expected_feature_count} features; found {len(feature_ids)}."
        )
    if expected_sample_count is not None and len(sample_titles) != expected_sample_count:
        raise ValueError(
            f"Expected {expected_sample_count} samples; found {len(sample_titles)}."
        )
    if len(feature_ids) != len(set(feature_ids)):
        raise ValueError("GSE248835 normalized matrix contains duplicate feature IDs.")
    if len(sample_titles) != len(set(sample_titles)):
        raise ValueError("GSE248835 normalized matrix contains duplicate sample columns.")
    if sample_titles != expected_sample_titles:
        if set(sample_titles) != set(expected_sample_titles):
            raise ValueError("GSE248835 normalized matrix columns do not match GEO sample titles.")
        raise ValueError(
            "GSE248835 normalized matrix columns are not in the GEO Series Matrix sample order."
        )
    numeric = frame.apply(pd.to_numeric, errors="coerce").to_numpy(dtype="float64")
    if not pd.notna(numeric).all():
        raise ValueError("GSE248835 normalized matrix contains missing or non-numeric values.")
    if not (numeric >= 0).all():
        raise ValueError("GSE248835 normalized matrix contains negative values.")
    return {
        "feature_count": len(feature_ids),
        "sample_count": len(sample_titles),
        "unique_feature_count": len(set(feature_ids)),
        "unique_sample_count": len(set(sample_titles)),
        "series_matrix_sample_order_exact": True,
        "all_values_finite_numeric": bool(pd.notna(numeric).all()),
        "minimum_value": float(numeric.min()),
        "maximum_value": float(numeric.max()),
        "matrix_type": "author-normalized NanoString linear counts; not raw RCC counts",
    }


def write_outputs(
    output_dir: Path,
    records: list[dict[str, str]],
    metadata_summary: dict[str, Any],
    matrix_summary: dict[str, Any],
    series_matrix_path: Path,
    normalized_matrix_path: Path,
) -> dict[str, Any]:
    manifest_path = output_dir / "GSE248835_sample_manifest.csv"
    with manifest_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=MANIFEST_FIELDS)
        writer.writeheader()
        for record in records:
            writer.writerow(
                {
                    "gsm_accession": record["gsm_accession"],
                    "sample_title": record["sample_title"],
                    "visit": record.get("visit", ""),
                    "treatment_arm": record["treatment arm"],
                    "baseline_tumor_burden_spd": record.get("baseline tumor burden (spd)", ""),
                    "cell_of_origin": record.get("cell of origin", ""),
                    "ongoing_2grps": record.get("ongoing_2grps", ""),
                    "ongoing_response": record.get("ongoing.response", ""),
                    "duration_of_response_months": record.get("duration.of.response.months", ""),
                    "duration_of_response_event": record.get("duration.of.response.event", ""),
                    "event_free_survival_months": record["event.free.survival.months"],
                    "event_free_survival_event": record["event.free.survival.event"],
                    "histologically_proven_dlbcl_group": record.get("histologically.proven.dlbcl.group", ""),
                    "grade3_ne": record["grade3_ne"],
                    "grade3_crs": record["grade3_crs"],
                }
            )

    file_records = []
    for path, url, role in (
        (series_matrix_path, SERIES_MATRIX_URL, "geo_series_matrix"),
        (normalized_matrix_path, NORMALIZED_MATRIX_URL, "normalized_expression_matrix"),
    ):
        file_records.append(
            {
                "file": path.relative_to(ROOT).as_posix(),
                "bytes": path.stat().st_size,
                "sha256": sha256_file(path),
                "source_url": url,
                "role": role,
            }
        )

    report = {
        "accession": ACCESSION,
        "status": "sample_level_metadata_and_expression_reconciled",
        "source": SOURCE_COMMIT_CONTEXT,
        "downloaded_files": file_records,
        "sample_metadata": metadata_summary,
        "normalized_matrix": matrix_summary,
        "manifest_file": manifest_path.relative_to(ROOT).as_posix(),
        "manifest_sha256": sha256_file(manifest_path),
        "permitted_use": (
            "Orthogonal tumor-tissue research reference only. Do not pool with plasma cfRNA, "
            "do not claim direct validation of the GSE325315 cfRNA classifier, and do not train "
            "stand-alone toxicity predictors from the sparse severe-event counts."
        ),
        "toxicity_model_training_allowed": False,
        "clinical_use": False,
        "limitations": [
            "GEO records are biospecimen/sample identifiers; a direct patient-identifier crosswalk is not supplied.",
            "Only 11 axi-cel samples have grade 3 CRS and 26 have grade 3 neurotoxicity; the SOC arm is not a CAR-T toxicity comparator.",
            "The normalized NanoString tumor-tissue matrix is a different modality from plasma cfRNA and must remain a separate schema.",
            "The source study and later published signatures use this same ZUMA-7 dataset; it is not an independent validation cohort for those signatures.",
            "This intake does not train a model or perform a survival analysis.",
        ],
    }
    report_path = output_dir / "GSE248835_intake_report.json"
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return report


def update_candidate_registry(report: dict[str, Any]) -> None:
    registry_path = ROOT / "data" / "real" / "candidate_studies.json"
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    candidate = next(
        item for item in registry["candidates"] if item.get("accession") == ACCESSION
    )
    candidate["data_in_repository"] = True
    candidate["status"] = "public_sample_level_metadata_and_expression_reconciled_research_only"
    candidate["downloaded_files"] = report["downloaded_files"]
    candidate["sample_mapping"] = {
        "status": "geo_gsm_to_sample_title_to_expression_column_exact",
        "sample_count": report["sample_metadata"]["sample_count"],
        "unique_gsm_count": report["sample_metadata"]["unique_gsm_count"],
        "unique_sample_title_count": report["sample_metadata"]["unique_sample_title_count"],
        "sample_unit": report["sample_metadata"]["sample_unit"],
        "manifest_file": report["manifest_file"],
        "manifest_sha256": report["manifest_sha256"],
    }
    candidate["endpoint_reconciliation"] = {
        "status": "sample_level_treatment_arm_efs_and_grade3_toxicity_fields_reconciled",
        "by_arm": report["sample_metadata"]["by_arm"],
        "missing_value_counts": report["sample_metadata"]["missing_value_counts"],
        "survival_time_unit": "months",
        "time_to_event_analysis_performed": False,
        "toxicity_model_training_allowed": False,
    }
    candidate["permitted_use"] = report["permitted_use"]
    candidate["quality_gates"] = [
        "The 256 GEO biospecimen records map one-to-one to 256 normalized expression columns by exact sample title; this is sample-level reconciliation, not a direct patient-identity crosswalk.",
        "Treatment arm is explicitly annotated: 134 axi-cel and 122 standard-of-care samples. Keep arms separate for all CAR-T-specific analyses.",
        "EFS time (months) and event indicator, ongoing response, grade 3 CRS and grade 3 neurotoxicity annotations are available in GEO sample characteristics.",
        "Only 11 axi-cel samples have grade 3 CRS and 26 have grade 3 neurotoxicity; do not train stand-alone toxicity predictors from these sparse event counts.",
        "The SOC arm has no grade 3 CRS events and one grade 3 neurotoxicity event; it is not a CAR-T toxicity comparator.",
        "The matrix is normalized NanoString tumor tissue (817 features), not plasma cfRNA. Do not merge expression values or claim direct validation of the GSE325315 cfRNA classifier.",
        "The source study and later gene-signature publications use this same ZUMA-7 cohort; this dataset is not an independent validation cohort for those signatures.",
        "No model training or survival analysis is performed by the current intake workflow.",
    ]
    registry_path.write_text(
        json.dumps(registry, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=ROOT / "data" / "real" / ACCESSION)
    args = parser.parse_args()
    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    series_matrix_path = output_dir / "GSE248835_series_matrix.txt.gz"
    normalized_matrix_path = output_dir / "GSE248835_Normalized_data.csv.gz"
    download_file(SERIES_MATRIX_URL, series_matrix_path)
    download_file(NORMALIZED_MATRIX_URL, normalized_matrix_path)

    records = parse_series_matrix(series_matrix_path)
    metadata_summary = validate_cohort_metadata(records)
    matrix_summary = audit_normalized_matrix(
        normalized_matrix_path,
        [record["sample_title"] for record in records],
    )
    report = write_outputs(
        output_dir,
        records,
        metadata_summary,
        matrix_summary,
        series_matrix_path,
        normalized_matrix_path,
    )
    update_candidate_registry(report)
    print(
        json.dumps(
            {
                "accession": ACCESSION,
                "sample_count": metadata_summary["sample_count"],
                "feature_count": matrix_summary["feature_count"],
                "arm_counts": metadata_summary["treatment_arm_counts"],
                "report": report["manifest_file"],
                "clinical_use": False,
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
