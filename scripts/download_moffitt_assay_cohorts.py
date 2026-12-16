#!/usr/bin/env python3
"""Download and audit the independent-center Moffitt CAR-T tumor assay subseries.

GSE153437 (bulk RNA-seq) and GSE153438 (NanoString) are related subseries
within GSE153439. This workflow preserves assay boundaries, audits the shared
specimen-token crosswalk, and never trains or promotes a clinical model.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import re
import urllib.request

from barekat_cell_therapy.core.network import open_public_https
from io import StringIO
from pathlib import Path
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SERIES = {
    "GSE153437": {
        "series_matrix_url": (
            "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE153nnn/GSE153437/"
            "matrix/GSE153437_series_matrix.txt.gz"
        ),
        "expression_url": (
            "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE153nnn/GSE153437/"
            "suppl/GSE153437_read_counts_normalized_20200414.csv.gz"
        ),
        "neurotoxicity_key": "severe_neurotoxicity_grade3_4",
        "matrix_kind": "DESeq2-normalized tumor bulk RNA-seq; not raw counts",
        "sample_identifier": "GEO Sample_description code",
        "feature_identifier": "GencodeID",
        "minimum_features": 1000,
    },
    "GSE153438": {
        "series_matrix_url": (
            "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE153nnn/GSE153438/"
            "matrix/GSE153438_series_matrix.txt.gz"
        ),
        "expression_url": None,
        "neurotoxicity_key": "neurotoxicity",
        "matrix_kind": "GEO series-matrix NanoString normalized intensity; not raw RCC",
        "sample_identifier": "GEO GSM accession",
        "feature_identifier": "ID_REF",
        "minimum_features": 500,
    },
}
EXPERIMENT_RE = re.compile(r"(EXP\d+RNA\d+)", re.IGNORECASE)
CROSSWALK_RELATIVE = Path("GSE153439") / "moffitt_assay_crosswalk.csv"
MANIFEST_FIELDS = [
    "gsm_accession",
    "sample_title",
    "sample_description",
    "experiment_id",
    "response",
    "neurotoxicity",
]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download_gzip(url: str, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".part")
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "CellForge-Research-Data-Intake/1.0"},
    )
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


def _geo_values(line: str) -> list[str]:
    return next(csv.reader([line.rstrip("\r\n")], delimiter="\t"))


def parse_series_matrix_metadata(
    path: Path, accession: str, *, expected_count: int | None = None
) -> list[dict[str, str]]:
    """Parse sample accession/title/description and repeated characteristics."""
    gsm_ids: list[str] = []
    titles: list[str] = []
    descriptions: list[str] = []
    characteristics: dict[str, list[str]] = {}

    with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as handle:
        for line in handle:
            if line.startswith("!Sample_geo_accession\t"):
                gsm_ids = [value.strip() for value in _geo_values(line)[1:]]
            elif line.startswith("!Sample_title\t"):
                titles = [value.strip() for value in _geo_values(line)[1:]]
            elif line.startswith("!Sample_description\t"):
                descriptions = [value.strip() for value in _geo_values(line)[1:]]
            elif line.startswith("!Sample_characteristics_ch1\t"):
                values = [value.strip() for value in _geo_values(line)[1:]]
                if not values:
                    continue
                key, separator, _ = values[0].partition(":")
                if not separator:
                    raise ValueError(f"{accession}: malformed sample characteristic row.")
                normalized_key = key.strip().lower()
                if normalized_key in characteristics:
                    raise ValueError(
                        f"{accession}: duplicate sample characteristic key {normalized_key!r}."
                    )
                parsed: list[str] = []
                for value in values:
                    value_key, value_separator, value_text = value.partition(":")
                    if not value_separator or value_key.strip().lower() != normalized_key:
                        raise ValueError(
                            f"{accession}: inconsistent values for {normalized_key!r}."
                        )
                    parsed.append(value_text.strip())
                characteristics[normalized_key] = parsed

    if expected_count is None:
        expected_count = 25 if accession == "GSE153437" else 36
    if len(gsm_ids) != expected_count or len(titles) != expected_count:
        raise ValueError(
            f"{accession}: expected {expected_count} GSMs and titles; "
            f"found {len(gsm_ids)} and {len(titles)}."
        )
    if len(gsm_ids) != len(set(gsm_ids)) or len(titles) != len(set(titles)):
        raise ValueError(f"{accession}: duplicate GSM accessions or sample titles.")
    if not descriptions:
        descriptions = [""] * len(gsm_ids)
    if len(descriptions) != len(gsm_ids):
        raise ValueError(f"{accession}: sample descriptions are misaligned.")

    config = SERIES[accession]
    required = {"response", config["neurotoxicity_key"]}
    if not required.issubset(characteristics):
        raise ValueError(
            f"{accession}: missing required characteristics {sorted(required - set(characteristics))}."
        )
    for key, values in characteristics.items():
        if len(values) != len(gsm_ids):
            raise ValueError(f"{accession}: characteristic {key!r} has wrong sample count.")

    records: list[dict[str, str]] = []
    seen_experiments: set[str] = set()
    for index, (gsm, title, description) in enumerate(
        zip(gsm_ids, titles, descriptions, strict=True)
    ):
        match = EXPERIMENT_RE.search(title)
        experiment_id = match.group(1).upper() if match else ""
        if experiment_id and experiment_id in seen_experiments:
            raise ValueError(f"{accession}: duplicate EXP specimen token {experiment_id}.")
        if experiment_id:
            seen_experiments.add(experiment_id)
        response = characteristics["response"][index]
        neurotoxicity = characteristics[config["neurotoxicity_key"]][index]
        if response not in {"DR", "NDR", "Insufficient Followup"}:
            raise ValueError(f"{accession}: unexpected response label {response!r}.")
        if neurotoxicity not in {"High", "Low"}:
            raise ValueError(f"{accession}: unexpected neurotoxicity label {neurotoxicity!r}.")
        records.append(
            {
                "gsm_accession": gsm,
                "sample_title": title,
                "sample_description": description,
                "experiment_id": experiment_id,
                "response": response,
                "neurotoxicity": neurotoxicity,
            }
        )

    if accession == "GSE153437" and any(not row["sample_description"] for row in records):
        raise ValueError("GSE153437 requires the GEO sample-description code for matrix mapping.")
    if accession == "GSE153437" and len(
        {row["sample_description"] for row in records}
    ) != expected_count:
        raise ValueError("GSE153437 sample-description codes are not unique.")
    return records


def parse_series_matrix_expression(path: Path) -> pd.DataFrame:
    """Extract the GEO series-matrix expression table without metadata rows."""
    with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as handle:
        lines = handle.readlines()
    start = next(
        (index for index, line in enumerate(lines) if line.strip().lower() == "!series_matrix_table_begin"),
        None,
    )
    if start is None:
        raise ValueError(f"No !series_matrix_table_begin marker in {path.name}.")
    end = next(
        (
            index
            for index in range(start + 1, len(lines))
            if lines[index].strip().lower() == "!series_matrix_table_end"
        ),
        None,
    )
    if end is None:
        raise ValueError(f"No !series_matrix_table_end marker in {path.name}.")
    table = "".join(lines[start + 1 : end])
    frame = pd.read_csv(StringIO(table), sep="\t", dtype=str)
    if frame.empty or frame.columns[0] != "ID_REF":
        raise ValueError(f"{path.name}: expression table must start with ID_REF.")
    return frame


def audit_expression_frame(
    frame: pd.DataFrame,
    *,
    accession: str,
    records: list[dict[str, str]],
    matrix_path: Path,
) -> dict[str, Any]:
    config = SERIES[accession]
    if accession == "GSE153437":
        required_annotation = {"GencodeID", "GeneType", "GeneName"}
        if not required_annotation.issubset(frame.columns):
            raise ValueError(
                f"GSE153437 normalized matrix missing columns {sorted(required_annotation - set(frame.columns))}."
            )
        feature_column = "GencodeID"
        sample_columns = [column for column in frame.columns if column not in required_annotation]
        expected_samples = {row["sample_description"] for row in records}
    else:
        feature_column = "ID_REF"
        sample_columns = [column for column in frame.columns if column != feature_column]
        expected_samples = {row["gsm_accession"] for row in records}

    normalized_columns = [str(column).strip() for column in sample_columns]
    if len(normalized_columns) != len(set(normalized_columns)):
        raise ValueError(f"{accession}: duplicate expression-matrix sample columns.")
    if set(normalized_columns) != expected_samples:
        missing = sorted(expected_samples - set(normalized_columns))[:10]
        extra = sorted(set(normalized_columns) - expected_samples)[:10]
        raise ValueError(
            f"{accession}: expression columns do not exactly match GEO samples; "
            f"missing={missing}, extra={extra}."
        )

    features = frame[feature_column].astype(str).str.strip()
    if features.empty or features.eq("").any() or features.duplicated().any():
        raise ValueError(f"{accession}: empty or duplicate feature identifiers.")
    numeric = frame[sample_columns].apply(pd.to_numeric, errors="coerce").to_numpy(dtype="float64")
    if not pd.notna(numeric).all() or not all(math.isfinite(float(value)) for value in numeric.flat):
        raise ValueError(f"{accession}: expression matrix has non-numeric or non-finite values.")
    if (numeric < 0).any():
        raise ValueError(f"{accession}: expression matrix has negative values.")
    if len(features) < config["minimum_features"]:
        raise ValueError(
            f"{accession}: expected at least {config['minimum_features']} features; found {len(features)}."
        )

    return {
        "accession": accession,
        "matrix_type": config["matrix_kind"],
        "sample_identifier": config["sample_identifier"],
        "feature_identifier": config["feature_identifier"],
        "sample_count": len(normalized_columns),
        "feature_count": len(features),
        "unique_feature_count": int(features.nunique()),
        "unique_sample_count": len(set(normalized_columns)),
        "sample_column_set_exact": True,
        "all_values_finite_numeric": True,
        "all_values_non_negative": True,
        "minimum_value": float(numeric.min()),
        "maximum_value": float(numeric.max()),
        "expression_file": matrix_path.name,
        "expression_file_bytes": matrix_path.stat().st_size,
        "expression_file_sha256": sha256_file(matrix_path),
    }


def write_manifest(path: Path, records: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=MANIFEST_FIELDS)
        writer.writeheader()
        writer.writerows(records)


def read_crosswalk(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def validate_paired_crosswalk(
    rnaseq_records: list[dict[str, str]],
    nanostring_records: list[dict[str, str]],
    crosswalk_path: Path,
) -> dict[str, Any]:
    rnaseq_by_exp = {
        row["experiment_id"]: row for row in rnaseq_records if row["experiment_id"]
    }
    nano_by_exp = {
        row["experiment_id"]: row for row in nanostring_records if row["experiment_id"]
    }
    if len(rnaseq_by_exp) != 25 or len(nano_by_exp) != 26:
        raise ValueError(
            "Moffitt EXP specimen tokens changed: expected 25 RNA-seq and 26 NanoString IDs."
        )
    shared = sorted(set(rnaseq_by_exp) & set(nano_by_exp))
    if len(shared) != 15:
        raise ValueError(f"Expected 15 shared Moffitt specimen IDs; found {len(shared)}.")

    rows = read_crosswalk(crosswalk_path)
    if len(rows) != len(shared):
        raise ValueError("Committed Moffitt crosswalk row count does not match GEO metadata.")
    crosswalk_by_exp = {row["experiment_id"]: row for row in rows}
    if set(crosswalk_by_exp) != set(shared):
        raise ValueError("Committed Moffitt crosswalk EXP IDs do not match current GEO metadata.")

    response_matches = 0
    toxicity_matches = 0
    discordant: list[dict[str, str]] = []
    for experiment_id in shared:
        left = rnaseq_by_exp[experiment_id]
        right = nano_by_exp[experiment_id]
        row = crosswalk_by_exp[experiment_id]
        expected = {
            "gse153437_gsm": left["gsm_accession"],
            "gse153437_sample_title": left["sample_title"],
            "gse153437_response": left["response"],
            "gse153437_severe_neurotoxicity_grade3_4": left["neurotoxicity"],
            "gse153438_gsm": right["gsm_accession"],
            "gse153438_sample_title": right["sample_title"],
            "gse153438_response": right["response"],
            "gse153438_neurotoxicity": right["neurotoxicity"],
        }
        for key, value in expected.items():
            if row.get(key) != value:
                raise ValueError(
                    f"Moffitt crosswalk mismatch for {experiment_id}: {key}."
                )
        response_agrees = left["response"] == right["response"]
        toxicity_agrees = left["neurotoxicity"] == right["neurotoxicity"]
        if row.get("response_label_agreement") != ("PASS" if response_agrees else "DISCORDANT"):
            raise ValueError(f"Moffitt response agreement flag is wrong for {experiment_id}.")
        if row.get("neurotoxicity_label_agreement") != (
            "PASS" if toxicity_agrees else "DISCORDANT"
        ):
            raise ValueError(f"Moffitt neurotoxicity agreement flag is wrong for {experiment_id}.")
        response_matches += int(response_agrees)
        toxicity_matches += int(toxicity_agrees)
        if not toxicity_agrees:
            discordant.append(
                {
                    "experiment_id": experiment_id,
                    "gse153437_neurotoxicity": left["neurotoxicity"],
                    "gse153438_neurotoxicity": right["neurotoxicity"],
                }
            )

    if response_matches != 15 or toxicity_matches != 14:
        raise ValueError(
            f"Moffitt label concordance changed: response={response_matches}/15, "
            f"neurotoxicity={toxicity_matches}/15."
        )
    if [item["experiment_id"] for item in discordant] != ["EXP964RNA13"]:
        raise ValueError("The known neurotoxicity-label discrepancy changed; review source records.")

    return {
        "shared_experiment_id_count": len(shared),
        "shared_experiment_ids": shared,
        "response_label_agreement": {
            "matched": response_matches,
            "total": len(shared),
            "status": "PASS",
        },
        "neurotoxicity_label_agreement": {
            "matched": toxicity_matches,
            "discordant": len(discordant),
            "total": len(shared),
            "status": "REVIEW_REQUIRED",
        },
        "discordant_neurotoxicity_labels": discordant,
        "cohort_relationship": (
            "GSE153437 and GSE153438 are paired assay subseries within GSE153439, "
            "not independent cohorts."
        ),
        "crosswalk_interpretation": (
            "EXP tokens establish specimen-level matching only; they do not establish "
            "direct patient identity."
        ),
        "clinical_use": False,
        "model_training_allowed": False,
    }


def update_candidate_registry(
    output_root: Path,
    cohort_reports: dict[str, dict[str, Any]],
    paired_report: dict[str, Any],
) -> None:
    path = output_root / "candidate_studies.json"
    if not path.is_file():
        raise FileNotFoundError(f"Candidate-study registry is missing: {path}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    for accession in SERIES:
        candidate = next(
            (item for item in payload.get("candidates", []) if item.get("accession") == accession),
            None,
        )
        if candidate is None:
            raise ValueError(f"{accession} is not registered in candidate_studies.json.")
        report = cohort_reports[accession]
        candidate["data_in_repository"] = True
        candidate["expression_data_in_repository"] = True
        candidate["metadata_in_repository"] = True
        candidate["metadata_sample_mapping_review"] = "RECONCILED"
        candidate["metadata_intake_report_file"] = (
            f"data/real/{accession}/{accession}_expression_qc_report.json"
        )
        candidate["metadata_files"] = [
            f"data/real/{accession}/{accession}_sample_manifest.csv",
            f"data/real/{accession}/{accession}_expression_qc_report.json",
        ]
        candidate["downloaded_files"] = report["downloaded_files"]
        candidate["status"] = (
            "public_expression_and_sample_metadata_ingested_orthogonal_research_only"
        )
        candidate["assay_pairing_audit"] = paired_report
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run(output_root: Path) -> dict[str, Any]:
    output_root.mkdir(parents=True, exist_ok=True)
    cohort_records: dict[str, list[dict[str, str]]] = {}
    cohort_reports: dict[str, dict[str, Any]] = {}

    for accession, config in SERIES.items():
        cohort_dir = output_root / accession
        cohort_dir.mkdir(parents=True, exist_ok=True)
        series_path = cohort_dir / f"{accession}_series_matrix.txt.gz"
        download_gzip(config["series_matrix_url"], series_path)
        records = parse_series_matrix_metadata(series_path, accession)
        cohort_records[accession] = records
        manifest_path = cohort_dir / f"{accession}_sample_manifest.csv"
        write_manifest(manifest_path, records)

        downloaded = [
            {
                "file": str(series_path.relative_to(output_root.parent)),
                "role": "geo_series_matrix_and_sample_metadata",
                "source_url": config["series_matrix_url"],
                "bytes": series_path.stat().st_size,
                "sha256": sha256_file(series_path),
            },
            {
                "file": str(manifest_path.relative_to(output_root.parent)),
                "role": "reconciled_sample_manifest",
                "bytes": manifest_path.stat().st_size,
                "sha256": sha256_file(manifest_path),
            },
        ]

        if accession == "GSE153437":
            expression_path = cohort_dir / "GSE153437_read_counts_normalized_20200414.csv.gz"
            download_gzip(config["expression_url"], expression_path)
            frame = pd.read_csv(expression_path, compression="gzip", dtype=str)
        else:
            expression_path = series_path
            frame = parse_series_matrix_expression(series_path)

        expression_report = audit_expression_frame(
            frame,
            accession=accession,
            records=records,
            matrix_path=expression_path,
        )
        if accession == "GSE153437":
            expression_report["gene_symbol_annotation_column"] = "GeneName"
            expression_report["gene_stable_id_column"] = "GencodeID"
        else:
            expression_report["gene_symbol_identifier_column"] = "ID_REF"

        if accession == "GSE153437":
            downloaded.append(
                {
                    "file": str(expression_path.relative_to(output_root.parent)),
                    "role": "submitter_normalized_bulk_rnaseq_expression_matrix",
                    "source_url": config["expression_url"],
                    "bytes": expression_path.stat().st_size,
                    "sha256": sha256_file(expression_path),
                }
            )
        expression_report["source_files"] = downloaded
        expression_report["clinical_use"] = False
        expression_report["model_training_allowed"] = False
        expression_report["permitted_use"] = (
            "Orthogonal, exploratory tumor-microenvironment signature research only; "
            "not a plasma cfRNA classifier validation set or clinical toxicity model."
        )
        report_path = cohort_dir / f"{accession}_expression_qc_report.json"
        report_path.write_text(
            json.dumps(expression_report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        cohort_reports[accession] = {
            "expression_qc": expression_report,
            "downloaded_files": downloaded,
            "report_file": str(report_path.relative_to(output_root.parent)),
        }

    paired_report = validate_paired_crosswalk(
        cohort_records["GSE153437"],
        cohort_records["GSE153438"],
        output_root / CROSSWALK_RELATIVE,
    )
    paired_report["source_series"] = {
        accession: {
            "series_matrix_sha256": sha256_file(
                output_root / accession / f"{accession}_series_matrix.txt.gz"
            ),
            "sample_count": len(cohort_records[accession]),
        }
        for accession in SERIES
    }
    paired_path = output_root / "GSE153439" / "paired_assay_qc_report.json"
    paired_path.write_text(
        json.dumps(paired_report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    update_candidate_registry(output_root, cohort_reports, paired_report)

    return {
        "cohorts": {
            accession: {
                "sample_count": report["expression_qc"]["sample_count"],
                "feature_count": report["expression_qc"]["feature_count"],
                "status": "PASS",
            }
            for accession, report in cohort_reports.items()
        },
        "paired_assay_audit": paired_report,
        "clinical_use": False,
        "model_training_allowed": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=ROOT / "data" / "real",
        help="Root directory containing the real-data cohort registry.",
    )
    args = parser.parse_args()
    result = run(args.output_dir)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
