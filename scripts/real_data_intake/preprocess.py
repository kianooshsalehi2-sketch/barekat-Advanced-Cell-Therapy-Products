#!/usr/bin/env python3
"""Assay-specific preprocessing and patient-level splits for public CAR-T cohorts.

This pipeline deliberately keeps cfRNA and scRNA-seq as separate assays. It
aggregates single-cell counts to the patient level before splitting, so cells
from one patient can never cross train/validation/test boundaries. It does not
fit a predictive model or claim clinical validation.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import math
import random
import re
import tarfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, TextIO

import numpy as np

SEED = 20261217


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_csv(path: Path, delimiter: str = ",") -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle, delimiter=delimiter))


def read_gzip_csv(path: Path, delimiter: str) -> tuple[list[str], list[list[str]]]:
    with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle, delimiter=delimiter)
        header = next(reader)
        rows = [row for row in reader]
    return header, rows


def write_gzip_csv(path: Path, header: list[str], rows: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8", newline="", compresslevel=6) as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


def allocation_counts(n: int, proportions: list[float]) -> list[int]:
    raw = [n * proportion for proportion in proportions]
    counts = [math.floor(value) for value in raw]
    remainder = n - sum(counts)
    order = sorted(range(len(raw)), key=lambda index: (raw[index] - counts[index], -index), reverse=True)
    for index in order[:remainder]:
        counts[index] += 1
    return counts


def stratified_patient_splits(
    rows: list[dict[str, str]],
    roles: list[str],
    proportions: list[float],
    seed: int = SEED,
    label_field: str = "response_label",
    patient_field: str = "patient_id_pseudonym",
) -> dict[str, str]:
    """Return a deterministic, exhaustive patient->split mapping, stratified by outcome."""
    if len(roles) != len(proportions) or not roles:
        raise ValueError("roles and proportions must have the same non-zero length")
    if not math.isclose(sum(proportions), 1.0, abs_tol=1e-8) or any(p < 0 for p in proportions):
        raise ValueError("split proportions must be non-negative and sum to 1")
    patient_ids = [row[patient_field] for row in rows]
    if len(patient_ids) != len(set(patient_ids)):
        raise ValueError("patient IDs must be unique before splitting")
    by_label: dict[str, list[str]] = defaultdict(list)
    for row in rows:
        label = row[label_field].strip()
        if label not in {"R", "NR"}:
            raise ValueError(f"unsupported outcome label for {row[patient_field]}: {label!r}")
        by_label[label].append(row[patient_field])

    output: dict[str, str] = {}
    for label_index, label in enumerate(sorted(by_label)):
        patient_group = sorted(by_label[label])
        random.Random(seed + label_index).shuffle(patient_group)
        counts = allocation_counts(len(patient_group), proportions)
        cursor = 0
        for role, count in zip(roles, counts):
            for patient_id in patient_group[cursor : cursor + count]:
                output[patient_id] = role
            cursor += count
    if set(output) != set(patient_ids):
        raise RuntimeError("split generation was not exhaustive")
    if len(output) != len(patient_ids):
        raise RuntimeError("split generation contains duplicate patient assignment")
    return output


def log1p_cpm(counts: np.ndarray) -> np.ndarray:
    """Column-wise log(1 + counts-per-million), without cross-sample fitting."""
    if counts.ndim != 2 or counts.shape[0] == 0 or counts.shape[1] == 0:
        raise ValueError("counts must be a non-empty 2-D matrix")
    if np.any(counts < 0):
        raise ValueError("counts matrix contains negative values")
    library_sizes = counts.sum(axis=0, dtype=np.float64)
    if np.any(library_sizes <= 0):
        raise ValueError("one or more samples have zero library size")
    return np.log1p(counts.astype(np.float64) / library_sizes[np.newaxis, :] * 1_000_000.0)


def write_split_manifest(
    path: Path,
    rows: list[dict[str, str]],
    splits: dict[str, str],
    source: str,
    extra_fields: list[str] | None = None,
) -> dict[str, Any]:
    extras = extra_fields or []
    fields = ["patient_id_pseudonym", "response_label", "split", "source_dataset", *extras]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            output = dict(row)
            output["split"] = splits[row["patient_id_pseudonym"]]
            output["source_dataset"] = source
            writer.writerow(output)
    return {
        "patient_count": len(rows),
        "split_counts": dict(Counter(splits.values())),
        "outcome_counts": dict(Counter(row["response_label"] for row in rows)),
        "split_outcome_counts": {
            f"{split}|{label}": sum(
                1 for row in rows
                if splits[row["patient_id_pseudonym"]] == split and row["response_label"] == label
            )
            for split in sorted(set(splits.values()))
            for label in ("R", "NR")
        },
        "patient_ids_unique": len(splits) == len(set(splits)),
        "all_patients_assigned_once": set(splits) == {row["patient_id_pseudonym"] for row in rows},
    }


def process_gse325315(root: Path, output_root: Path) -> dict[str, Any]:
    source = root / "data/raw/GSE325315/GSE325315_counts_raw_cart_paper.csv.gz"
    crosswalk_path = root / "data/processed/GSE325315/patient_outcome_crosswalk.csv"
    if not source.exists() or not crosswalk_path.exists():
        raise FileNotFoundError("GSE325315 count matrix or reconciled patient crosswalk is missing")

    crosswalk = read_csv(crosswalk_path)
    if not crosswalk:
        raise ValueError("GSE325315 patient outcome crosswalk is empty")
    patient_field = (
        "patient_id_pseudonym"
        if "patient_id_pseudonym" in crosswalk[0]
        else "subject_id_pseudonym"
    )
    if any(not row.get(patient_field, "").strip() for row in crosswalk):
        raise ValueError(f"GSE325315 crosswalk has blank {patient_field} values")
    # GEO's reconciled GSE325315 file uses subject_id_pseudonym; normalize it
    # to the pipeline's common patient_id_pseudonym key without losing source fields.
    crosswalk = [
        {**row, "patient_id_pseudonym": row[patient_field].strip()}
        for row in crosswalk
    ]
    crosswalk_by_sample = {row["matrix_column"].strip().lower(): row for row in crosswalk}
    if len(crosswalk_by_sample) != len(crosswalk):
        raise ValueError("GSE325315 crosswalk has duplicate matrix sample identifiers")

    feature_ids: list[str] = []
    sample_ids: list[str] = []
    count_rows: list[list[int]] = []
    with gzip.open(source, "rt", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader)
        if len(header) < 2 or header[0].strip().lower() not in {"gene_id", "gene", "feature_id"}:
            raise ValueError("Unexpected GSE325315 count matrix header")
        sample_ids = [value.strip().lower() for value in header[1:]]
        if set(sample_ids) != set(crosswalk_by_sample) or len(sample_ids) != len(crosswalk):
            raise ValueError("GSE325315 matrix columns do not exactly match the reconciled crosswalk")
        seen_features: set[str] = set()
        for line_number, row in enumerate(reader, start=2):
            if len(row) != len(header):
                raise ValueError(f"GSE325315 row {line_number} has {len(row)} fields, expected {len(header)}")
            feature_id = row[0].strip()
            if not feature_id or feature_id in seen_features:
                raise ValueError(f"GSE325315 feature identifier is blank or duplicated: {feature_id!r}")
            seen_features.add(feature_id)
            values: list[int] = []
            for value in row[1:]:
                numeric = float(value)
                if numeric < 0 or not numeric.is_integer():
                    raise ValueError(f"GSE325315 count is not a non-negative integer: {value!r}")
                values.append(int(numeric))
            feature_ids.append(feature_id)
            count_rows.append(values)

    counts = np.asarray(count_rows, dtype=np.int64)
    normalized = log1p_cpm(counts)
    normalized_path = output_root / "GSE325315/cfrna_log1p_cpm.csv.gz"

    def normalized_rows() -> Any:
        for feature_index, feature_id in enumerate(feature_ids):
            yield [feature_id, *[f"{value:.8g}" for value in normalized[feature_index, :]]]

    write_gzip_csv(normalized_path, ["gene_id", *sample_ids], normalized_rows())

    discovery_rows = [row for row in crosswalk if row["cohort"].strip() in {"Cohort 1", "Cohort 2"}]
    external_rows = [row for row in crosswalk if row["cohort"].strip() == "Cohort 3"]
    if len(discovery_rows) + len(external_rows) != len(crosswalk) or not external_rows:
        raise ValueError("GSE325315 cohort labels are incomplete or unexpected")
    discovery_splits = stratified_patient_splits(
        discovery_rows,
        roles=["train", "internal_validation"],
        proportions=[0.7, 0.3],
        seed=SEED,
    )
    all_splits = dict(discovery_splits)
    all_splits.update({row["patient_id_pseudonym"]: "study_reported_external_validation" for row in external_rows})
    if set(all_splits) != {row["patient_id_pseudonym"] for row in crosswalk}:
        raise ValueError("GSE325315 split manifest does not cover all patients")

    split_rows = [
        {
            "patient_id_pseudonym": row["patient_id_pseudonym"],
            "response_label": row["response_label"],
            "cohort": row["cohort"],
            "matrix_column": row["matrix_column"],
        }
        for row in crosswalk
    ]
    split_path = output_root / "GSE325315/patient_split_manifest.csv"
    split_report = write_split_manifest(
        split_path,
        split_rows,
        all_splits,
        "GSE325315",
        extra_fields=["cohort", "matrix_column"],
    )
    for row in split_rows:
        row["split"] = all_splits[row["patient_id_pseudonym"]]
    if any(row["split"] != "study_reported_external_validation" and row["cohort"] == "Cohort 3" for row in split_rows):
        raise RuntimeError("Cohort 3 leaked into discovery split")

    return {
        "status": "PASS",
        "assay": "pretreatment plasma cfRNA author-provided count matrix",
        "source_file": str(source.relative_to(root)),
        "source_sha256": sha256_file(source),
        "feature_count": len(feature_ids),
        "sample_count": len(sample_ids),
        "patient_count": len(crosswalk),
        "normalization": "per-sample counts per million followed by natural log1p; no fitting across samples",
        "normalized_matrix": str(normalized_path.relative_to(output_root)),
        "normalized_matrix_sha256": sha256_file(normalized_path),
        "split_manifest": str(split_path.relative_to(output_root)),
        "split_manifest_sha256": sha256_file(split_path),
        "split_report": split_report,
        "cohort_counts": dict(Counter(row["cohort"] for row in crosswalk)),
        "no_matrix_label_columns": True,
        "notes": [
            "The available GEO file is an author-provided count matrix, not raw FASTQ.",
            "Cohorts 1+2 are split at the patient level; Cohort 3 is held out as the study-reported validation cohort.",
            "Do not merge these cfRNA features with the scRNA-seq assay matrix.",
        ],
    }


def _read_tar_gzip_text(archive: tarfile.TarFile, member: tarfile.TarInfo) -> TextIO:
    stream = archive.extractfile(member)
    if stream is None:
        raise ValueError(f"Cannot read archive member {member.name}")
    gzip_stream = gzip.GzipFile(fileobj=stream, mode="rb")
    return io.TextIOWrapper(gzip_stream, encoding="utf-8-sig", newline="")


def _read_tar_gzip_rows(
    archive: tarfile.TarFile,
    member: tarfile.TarInfo,
    delimiter: str = "\t",
) -> list[list[str]]:
    with _read_tar_gzip_text(archive, member) as handle:
        return [row for row in csv.reader(handle, delimiter=delimiter)]


def validate_gse267097_pretreatment_sample(
    sample_record: dict[str, str],
    geo_accession: str,
) -> None:
    """Require GEO source metadata to explicitly identify baseline PBMC samples.

    The study design includes more than one biological sampling phase. Only
    matrix libraries whose GEO title explicitly identifies a pre-treatment or
    baseline PBMC sample may enter this prediction baseline.
    """
    source_name = sample_record.get("source_name_ch1", "").strip().lower()
    characteristics = sample_record.get("characteristics", "").strip().lower()
    title = sample_record.get("title", "").strip().lower()
    normalized_title = re.sub(r"[^a-z0-9]+", " ", title).strip()
    if "peripheral blood" not in source_name or "pbmcs" not in characteristics:
        raise ValueError(
            f"GSE267097 matrix sample is not documented as peripheral-blood PBMCs: {geo_accession}"
        )

    pre_treatment_markers = ("pre treatment", "pretreatment", "baseline", "apheresis")
    post_treatment_markers = (
        "infusion product",
        "post treatment",
        "post infusion",
        "day 7",
        "day 14",
        "4 week",
        "4wk",
        "6 month",
        "6mo",
        "12 month",
        "12mo",
    )
    if any(marker in normalized_title for marker in post_treatment_markers):
        raise ValueError(
            f"GSE267097 matrix sample is post-treatment/infusion-product, not baseline: "
            f"{geo_accession} ({title})"
        )
    if not any(marker in normalized_title for marker in pre_treatment_markers):
        raise ValueError(
            f"GSE267097 matrix sample title does not explicitly identify a pre-treatment/baseline "
            f"timepoint: {geo_accession} ({title})"
        )


def process_gse267097(root: Path, output_root: Path) -> dict[str, Any]:
    try:
        from scipy.io import mmread
    except ImportError as exc:  # pragma: no cover - workflow installs the dependency
        raise RuntimeError("scipy is required to read 10x Matrix Market data") from exc

    archive_path = root / "data/raw/GSE267097/GSE267097_RAW.tar"
    metadata_path = root / "data/raw/GSE267097/GSE267097_GEO_metadata.tsv.gz"
    crosswalk_path = root / "data/processed/GSE267097/patient_outcome_crosswalk.csv"
    inventory_path = root / "data/interim/GSE267097/file_inventory.txt"
    sample_manifest_path = root / "data/interim/GSE267097/geo_sample_manifest.tsv"
    for path in (archive_path, metadata_path, crosswalk_path, inventory_path, sample_manifest_path):
        if not path.exists():
            raise FileNotFoundError(f"Required GSE267097 input is missing: {path}")

    metadata = read_gzip_csv(metadata_path, "\t")
    metadata_headers, metadata_rows_raw = metadata
    all_metadata_rows = [dict(zip(metadata_headers, row)) for row in metadata_rows_raw]
    required_fields = {"BARCODE", "Library", "Patient_ID", "patient_barcode", "status"}
    if not required_fields.issubset(metadata_headers):
        raise ValueError(f"GSE267097 metadata lacks fields: {sorted(required_fields - set(metadata_headers))}")
    if "response_1m_or_3m" not in metadata_headers:
        raise ValueError("GSE267097 primary response field response_1m_or_3m is missing")
    unexpected_statuses = sorted({row["status"].strip() for row in all_metadata_rows} - {"Patient", "Healthy"})
    if unexpected_statuses:
        raise ValueError(f"GSE267097 contains unsupported cell status values: {unexpected_statuses}")

    crosswalk = read_csv(crosswalk_path)
    patients = [row for row in crosswalk]
    patient_by_id = {row["patient_id_pseudonym"]: row for row in patients}
    if len(patient_by_id) != len(patients):
        raise ValueError("GSE267097 patient crosswalk contains duplicate patient IDs")

    with inventory_path.open("r", encoding="utf-8") as handle:
        inventory = {line.strip() for line in handle if line.strip()}
    sample_manifest = read_csv(sample_manifest_path, delimiter="\t")
    sample_by_accession = {row["geo_sample_id"].strip(): row for row in sample_manifest}
    if len(sample_by_accession) != len(sample_manifest):
        raise ValueError("GSE267097 GEO sample manifest contains duplicate accessions")

    with tarfile.open(archive_path, "r:") as archive:
        members = {PurePosixPath(member.name).name: member for member in archive.getmembers() if member.isfile()}
        matrix_names = sorted(name for name in inventory if name.endswith("_matrix.mtx.gz"))
        if not matrix_names:
            raise ValueError("GEO file inventory contains no 10x matrix files")
        feature_specs: dict[str, dict[str, Any]] = {}
        matrix_sample_evidence: list[dict[str, str]] = []
        excluded_sample_evidence: list[dict[str, Any]] = []
        excluded_raw_cells = 0
        gene_ids: list[str] = []
        gene_names: dict[str, str] = {}

        # First pass reads the small feature tables only, defining a common gene axis.
        for matrix_name in matrix_names:
            prefix = matrix_name.removesuffix("_matrix.mtx.gz")
            library_match = re.match(r"^GSM\d+_(.+)$", prefix)
            if not library_match:
                raise ValueError(f"Cannot infer library name from matrix filename: {matrix_name}")
            library = library_match.group(1)
            geo_accession = prefix.split("_", 1)[0]
            sample_record = sample_by_accession.get(geo_accession)
            if sample_record is None:
                raise ValueError(f"10x matrix has no GEO SOFT sample record: {geo_accession}")
            barcode_name = f"{prefix}_barcodes.tsv.gz"
            feature_name = f"{prefix}_features.tsv.gz"
            try:
                validate_gse267097_pretreatment_sample(sample_record, geo_accession)
            except ValueError as exc:
                # A GEO sample without explicit baseline evidence must not enter
                # a pretreatment predictor. Keep it in the provenance/QC record,
                # count its barcodes, and exclude both its matrix and its cell
                # annotations from the supervised baseline.
                excluded_members = (matrix_name, barcode_name, feature_name)
                if any(name not in inventory or name not in members for name in excluded_members):
                    raise ValueError(
                        f"Cannot audit excluded sample {geo_accession}: one or more 10x files are missing"
                    ) from exc
                excluded_barcodes = _read_tar_gzip_rows(archive, members[barcode_name])
                excluded_raw_cells += len(excluded_barcodes)
                excluded_sample_evidence.append({
                    "geo_accession": geo_accession,
                    "library": library,
                    "title": sample_record.get("title", ""),
                    "source_name": sample_record.get("source_name_ch1", ""),
                    "timepoint_gate": "EXCLUDED: not explicitly verified as pretreatment/baseline PBMC",
                    "exclusion_reason": str(exc),
                    "raw_cell_count": len(excluded_barcodes),
                })
                continue
            matrix_sample_evidence.append({
                "geo_accession": geo_accession,
                "library": library,
                "title": sample_record.get("title", ""),
                "source_name": sample_record.get("source_name_ch1", ""),
                "timepoint_gate": "pre-treatment/baseline PASS",
            })
            for needed in (matrix_name, barcode_name, feature_name):
                if needed not in inventory or needed not in members:
                    raise ValueError(f"Missing expected 10x member {needed}")
            feature_rows = _read_tar_gzip_rows(archive, members[feature_name])
            selected_features: list[tuple[int, str, str]] = []
            for index, fields in enumerate(feature_rows):
                if len(fields) < 2:
                    raise ValueError(f"Malformed feature row in {feature_name}: {fields}")
                feature_id = fields[0].strip()
                feature_name_value = fields[1].strip()
                feature_type = fields[2].strip().lower() if len(fields) > 2 else "gene expression"
                if feature_type == "gene expression":
                    if not feature_id:
                        raise ValueError(f"Blank feature ID in {feature_name}")
                    selected_features.append((index, feature_id, feature_name_value))
                    if feature_id not in gene_names:
                        gene_ids.append(feature_id)
                        gene_names[feature_id] = feature_name_value
                    elif gene_names[feature_id] != feature_name_value:
                        raise ValueError(f"Inconsistent gene name for feature ID {feature_id}")
            if not selected_features:
                raise ValueError(f"No Gene Expression rows found in {feature_name}")
            feature_specs[library] = {
                "matrix_name": matrix_name,
                "barcode_name": barcode_name,
                "feature_rows_count": len(feature_rows),
                "selected_features": selected_features,
            }

        if not feature_specs:
            raise ValueError("No GEO 10x libraries passed the pre-treatment/baseline PBMC gate")
        if len(feature_specs) + len(excluded_sample_evidence) != len(matrix_names):
            raise ValueError("Some GEO 10x matrix libraries were neither selected nor explicitly excluded")
        if len(feature_specs) != len(set(feature_specs)):
            raise ValueError("Library names inferred from the eligible 10x matrices are not unique")

        eligible_libraries = set(feature_specs)
        metadata_rows = [
            row for row in all_metadata_rows if row["Library"].strip() in eligible_libraries
        ]
        excluded_metadata_rows_by_library = Counter(
            row["Library"].strip()
            for row in all_metadata_rows
            if row["Library"].strip() not in eligible_libraries
        )
        if not metadata_rows:
            raise ValueError("No annotated cell metadata rows belong to eligible baseline libraries")

        metadata_by_cell: dict[str, dict[str, str]] = {}
        metadata_keys: set[str] = set()
        source_patient_barcode_aliases: set[str] = set()
        source_patient_barcode_prefix_counts: Counter[str] = Counter()
        baseline_patient_ids: set[str] = set()
        for row in metadata_rows:
            library = row["Library"].strip()
            barcode = row["BARCODE"].strip()
            source_alias = row["patient_barcode"].strip()
            key = f"{library}_{barcode}"
            if not library or not barcode or not key:
                raise ValueError("GSE267097 baseline metadata contains a blank library/barcode key")
            if source_alias:
                # GEO's processed metadata may use an alias prefix different from
                # the 10x library name. Validate the barcode suffix and preserve
                # the source alias, while joining through Library + BARCODE.
                if source_alias.rsplit("_", 1)[-1] != barcode:
                    raise ValueError(
                        f"patient_barcode suffix disagrees with BARCODE for {library}: {source_alias}"
                    )
                if source_alias in source_patient_barcode_aliases:
                    raise ValueError(
                        f"GSE267097 baseline metadata has duplicate patient_barcode alias: {source_alias}"
                    )
                source_patient_barcode_aliases.add(source_alias)
                alias_prefix = source_alias.rsplit("_", 1)[0] if "_" in source_alias else source_alias
                source_patient_barcode_prefix_counts[alias_prefix] += 1
            if key in metadata_by_cell:
                raise ValueError(f"GSE267097 baseline metadata has duplicate Library + BARCODE key: {key}")
            metadata_by_cell[key] = row
            metadata_keys.add(key)
            if row["status"].strip() == "Patient":
                patient_id = row["Patient_ID"].strip()
                if patient_id not in patient_by_id:
                    raise ValueError(f"Patient_ID missing from reconciled crosswalk: {patient_id}")
                if row["response_1m_or_3m"].strip() != patient_by_id[patient_id]["response_label"].strip():
                    raise ValueError(f"Cell-level response conflicts with patient crosswalk for {patient_id}")
                baseline_patient_ids.add(patient_id)

        patients_baseline = [
            row for row in patients if row["patient_id_pseudonym"] in baseline_patient_ids
        ]
        patient_ids = sorted(baseline_patient_ids)
        if not patient_ids:
            raise ValueError("No treated patients have annotated cells in eligible baseline libraries")
        patient_index = {patient_id: index for index, patient_id in enumerate(patient_ids)}
        gene_index = {gene_id: index for index, gene_id in enumerate(gene_ids)}
        pseudobulk = np.zeros((len(gene_ids), len(patient_ids)), dtype=np.int64)
        patient_cell_counts: Counter[str] = Counter()
        healthy_cell_count = 0
        matrix_cell_count = 0
        observed_cell_keys: set[str] = set()
        observed_raw_cell_keys: set[str] = set()
        unannotated_raw_cells_by_library: Counter[str] = Counter()

        # Second pass processes one sparse matrix at a time to cap runner memory use.
        for library, spec in feature_specs.items():
            barcode_rows = _read_tar_gzip_rows(archive, members[spec["barcode_name"]])
            barcodes = [row[0].strip() for row in barcode_rows if row and row[0].strip()]
            if len(barcodes) != len(barcode_rows) or len(barcodes) != len(set(barcodes)):
                raise ValueError(f"Blank or duplicate barcodes in {spec['barcode_name']}")
            cell_metadata: list[dict[str, str] | None] = []
            for barcode in barcodes:
                key = f"{library}_{barcode}"
                if key in observed_raw_cell_keys:
                    raise ValueError(f"10x cell appears in more than one matrix: {key}")
                observed_raw_cell_keys.add(key)
                row = metadata_by_cell.get(key)
                if row is None:
                    # Some GEO 10x libraries contain cells not represented in the
                    # outcome-annotated metadata table. They are retained in the
                    # QC accounting but excluded from supervised pseudobulk; no
                    # patient or response label is inferred for them.
                    unannotated_raw_cells_by_library[library] += 1
                    cell_metadata.append(None)
                    continue
                if key in observed_cell_keys:
                    raise ValueError(f"Annotated 10x cell appears in more than one matrix: {key}")
                observed_cell_keys.add(key)
                cell_metadata.append(row)

            matrix_member = members[spec["matrix_name"]]
            with archive.extractfile(matrix_member) as compressed_matrix:
                if compressed_matrix is None:
                    raise ValueError(f"Cannot read matrix member {spec['matrix_name']}")
                with gzip.GzipFile(fileobj=compressed_matrix, mode="rb") as matrix_stream:
                    matrix = mmread(matrix_stream).tocsc()
            expected_shape = (spec["feature_rows_count"], len(barcodes))
            if matrix.shape != expected_shape:
                raise ValueError(
                    f"10x matrix dimensions do not match features/barcodes for {library}: "
                    f"{matrix.shape}, expected {expected_shape}"
                )
            if matrix.nnz and (np.any(matrix.data < 0) or not np.all(np.equal(matrix.data, np.floor(matrix.data)))):
                raise ValueError(f"Invalid non-negative integer counts in {spec['matrix_name']}")

            selected_features = spec["selected_features"]
            gene_row_indices = np.asarray([item[0] for item in selected_features], dtype=np.int64)
            feature_global_indices = np.asarray([gene_index[item[1]] for item in selected_features], dtype=np.int64)
            gene_matrix = matrix[gene_row_indices, :].tocsc()
            columns_by_patient: dict[str, list[int]] = defaultdict(list)
            for column, row in enumerate(cell_metadata):
                matrix_cell_count += 1
                if row is None:
                    continue
                if row["status"].strip() != "Patient":
                    healthy_cell_count += 1
                    continue
                patient_id = row["Patient_ID"].strip()
                columns_by_patient[patient_id].append(column)
                patient_cell_counts[patient_id] += 1
            for patient_id, columns in columns_by_patient.items():
                summed = np.asarray(gene_matrix[:, columns].sum(axis=1)).ravel().astype(np.int64)
                np.add.at(pseudobulk[:, patient_index[patient_id]], feature_global_indices, summed)

    missing_annotation_cells = sorted(metadata_keys - observed_cell_keys)
    if missing_annotation_cells:
        raise ValueError(
            "Some outcome-annotated metadata cells are absent from the raw 10x matrices: "
            f"missing_metadata_cells={len(missing_annotation_cells)}; "
            f"examples={missing_annotation_cells[:10]}"
        )
    if len(observed_cell_keys) != len(metadata_keys):
        raise RuntimeError("Annotated-cell coverage accounting is inconsistent")
    if set(patient_cell_counts) != set(patient_ids):
        missing_patients = sorted(set(patient_ids) - set(patient_cell_counts))
        raise ValueError(f"Some reconciled patients have no cells in 10x matrices: {missing_patients}")
    if (
        sum(patient_cell_counts.values())
        + healthy_cell_count
        + sum(unannotated_raw_cells_by_library.values())
        != matrix_cell_count
    ):
        raise RuntimeError("Cell aggregation accounting is inconsistent")

    normalized = log1p_cpm(pseudobulk)
    out_dir = output_root / "GSE267097"
    counts_path = out_dir / "patient_pseudobulk_counts.csv.gz"
    normalized_path = out_dir / "patient_pseudobulk_log1p_cpm.csv.gz"
    matrix_header = ["gene_id", "gene_name", *patient_ids]

    def count_rows() -> Any:
        for index, gene_id in enumerate(gene_ids):
            yield [gene_id, gene_names[gene_id], *pseudobulk[index, :].tolist()]

    def normalized_rows() -> Any:
        for index, gene_id in enumerate(gene_ids):
            yield [gene_id, gene_names[gene_id], *[f"{value:.8g}" for value in normalized[index, :]]]

    write_gzip_csv(counts_path, matrix_header, count_rows())
    write_gzip_csv(normalized_path, matrix_header, normalized_rows())

    split_splits = stratified_patient_splits(
        patients_baseline,
        roles=["train", "internal_validation", "held_out_test"],
        proportions=[0.7, 0.15, 0.15],
        seed=SEED + 1,
    )
    split_rows = []
    for row in patients_baseline:
        output = dict(row)
        output["cell_count"] = str(patient_cell_counts[row["patient_id_pseudonym"]])
        split_rows.append(output)
    split_path = out_dir / "patient_split_manifest.csv"
    split_report = write_split_manifest(
        split_path,
        split_rows,
        split_splits,
        "GSE267097",
        extra_fields=["product", "car_costimulation", "cell_count"],
    )

    return {
        "status": "PASS",
        "assay": "10x single-cell RNA-seq; treated-patient Gene Expression pseudobulk",
        "source_archive": str(archive_path.relative_to(root)),
        "source_archive_bytes": archive_path.stat().st_size,
        "source_archive_sha256": sha256_file(archive_path),
        "matrix_libraries_available": len(matrix_names),
        "matrix_libraries_processed": len(feature_specs),
        "matrix_libraries_excluded_nonbaseline_or_ambiguous": len(excluded_sample_evidence),
        "matrix_sample_evidence": matrix_sample_evidence,
        "matrix_sample_exclusion_evidence": excluded_sample_evidence,
        "sample_type_validation": "every included 10x matrix was cross-checked against GEO SOFT as peripheral-blood PBMCs",
        "sample_timepoint_validation": "only GEO sample titles explicitly identifying pre-treatment/baseline PBMCs entered the supervised matrix; ambiguous and nonbaseline titles were excluded",
        "matrix_sample_timepoint": "pre-treatment/baseline only",
        "matrix_cells_processed": matrix_cell_count,
        "raw_cells_in_excluded_nonbaseline_or_ambiguous_libraries": excluded_raw_cells,
        "annotated_cell_rows_all_libraries": len(all_metadata_rows),
        "annotated_cell_rows_baseline_eligible": len(metadata_rows),
        "annotated_metadata_rows_excluded_by_library": dict(excluded_metadata_rows_by_library),
        "matched_annotation_cells": len(observed_cell_keys),
        "annotated_metadata_cell_coverage_fraction": len(observed_cell_keys) / len(metadata_keys),
        "metadata_cell_join_key": "Library + BARCODE",
        "source_patient_barcode_alias_count": len(source_patient_barcode_aliases),
        "source_patient_barcode_alias_prefix_counts": dict(source_patient_barcode_prefix_counts),
        "patient_cells_aggregated": int(sum(patient_cell_counts.values())),
        "healthy_control_cells_excluded": healthy_cell_count,
        "unannotated_raw_cells_excluded": int(sum(unannotated_raw_cells_by_library.values())),
        "unannotated_raw_cells_excluded_by_library": dict(unannotated_raw_cells_by_library),
        "unmatched_metadata_cells": len(missing_annotation_cells),
        "patient_count_crosswalk": len(patients),
        "patient_count": len(patient_ids),
        "patients_excluded_without_verified_baseline_cells": len(patients) - len(patients_baseline),
        "patient_level_response_counts": dict(Counter(row["response_label"] for row in patients_baseline)),
        "product_patient_counts": dict(Counter(row["product"] for row in patients_baseline)),
        "feature_count_gene_expression": len(gene_ids),
        "normalization": "sum raw 10x counts across all cells per patient, then per-patient CPM and natural log1p",
        "pseudobulk_counts_matrix": str(counts_path.relative_to(output_root)),
        "pseudobulk_counts_sha256": sha256_file(counts_path),
        "normalized_matrix": str(normalized_path.relative_to(output_root)),
        "normalized_matrix_sha256": sha256_file(normalized_path),
        "split_manifest": str(split_path.relative_to(output_root)),
        "split_manifest_sha256": sha256_file(split_path),
        "split_report": split_report,
        "patient_cell_counts": dict(patient_cell_counts),
        "cell_level_rows_are_not_independent_patients": True,
        "notes": [
            "Healthy control cells are excluded from the CAR-T patient response model matrix.",
            "Patient-level pseudobulk aggregation occurs before any train/validation/test assignment.",
            "The split is internal to GSE267097 and is not an independent external validation cohort.",
            "Only Gene Expression features are retained; antibody capture/other modalities are excluded.",
            "Raw 10x cells without a corresponding outcome-annotated GEO_metadata.tsv row are excluded from supervised pseudobulk and counted by library; no patient/outcome labels are inferred for these cells.",
        ],
    }


def process_gse248835(root: Path, output_root: Path) -> dict[str, Any]:
    """Prepare an assay-specific exploratory matrix and patient-level splits for ZUMA-7.

    Author-normalized NanoString values are preserved as supplied. This is not
    cross-assay harmonization, model fitting, or independent clinical validation.
    """
    source = root / "data/raw/GSE248835/GSE248835_Normalized_data.csv.gz"
    crosswalk_path = root / "data/processed/GSE248835/patient_outcome_crosswalk.csv"
    if not source.exists() or not crosswalk_path.exists():
        raise FileNotFoundError("GSE248835 normalized matrix or reconciled patient crosswalk is missing")

    crosswalk = read_csv(crosswalk_path)
    if not crosswalk:
        raise ValueError("GSE248835 patient outcome crosswalk is empty")
    eligible = [
        row for row in crosswalk
        if row.get("eligible_for_axi_cel_response_analysis", "").strip().lower() == "true"
    ]
    if not eligible:
        raise ValueError("GSE248835 has no eligible, labelled axi-cel patients")

    patient_ids = [row.get("patient_id_pseudonym", "").strip() for row in eligible]
    sample_ids = [row.get("matrix_sample_column", "").strip() for row in eligible]
    if any(not value for value in patient_ids + sample_ids):
        raise ValueError("GSE248835 eligible crosswalk contains blank patient/sample identifiers")
    if len(patient_ids) != len(set(patient_ids)):
        raise ValueError("GSE248835 eligible crosswalk contains duplicate patient IDs")
    if len(sample_ids) != len(set(sample_ids)):
        raise ValueError("GSE248835 eligible crosswalk contains duplicate matrix sample columns")

    endpoint_map = {"sustained_response": "R", "treatment_failure": "NR"}
    split_rows: list[dict[str, str]] = []
    for row in eligible:
        endpoint = row.get("endpoint_label_axi_cel", "").strip()
        if endpoint not in endpoint_map:
            raise ValueError(f"Unsupported GSE248835 endpoint for {row['geo_sample_id']}: {endpoint!r}")
        split_rows.append({
            "patient_id_pseudonym": row["patient_id_pseudonym"],
            "response_label": endpoint_map[endpoint],
            "geo_sample_id": row["geo_sample_id"],
            "matrix_sample_column": row["matrix_sample_column"],
            "study_endpoint": endpoint,
        })

    header, matrix_rows = read_gzip_csv(source, ",")
    if len(header) < 2:
        raise ValueError("GSE248835 normalized matrix must include a feature column and sample columns")
    matrix_sample_ids = [value.strip() for value in header[1:]]
    if len(matrix_sample_ids) != len(set(matrix_sample_ids)):
        raise ValueError("GSE248835 normalized matrix has duplicate sample columns")
    if set(matrix_sample_ids) != {row["matrix_sample_column"] for row in crosswalk}:
        raise ValueError("GSE248835 matrix sample columns do not exactly match the reconciled crosswalk")

    selected_indices = [matrix_sample_ids.index(sample_id) for sample_id in sample_ids]
    feature_ids: list[str] = []
    feature_rows: list[list[str]] = []
    seen_features: set[str] = set()
    for line_number, row in enumerate(matrix_rows, start=2):
        if len(row) != len(header):
            raise ValueError(f"GSE248835 row {line_number} has {len(row)} fields, expected {len(header)}")
        feature_id = row[0].strip()
        if not feature_id or feature_id in seen_features:
            raise ValueError(f"GSE248835 feature identifier is blank or duplicated: {feature_id!r}")
        seen_features.add(feature_id)
        values = row[1:]
        for value in values:
            try:
                numeric = float(value)
            except ValueError as exc:
                raise ValueError(f"GSE248835 expression value is not numeric at {feature_id}: {value!r}") from exc
            if not math.isfinite(numeric):
                raise ValueError(f"GSE248835 expression value is not finite at {feature_id}: {value!r}")
        feature_ids.append(feature_id)
        feature_rows.append([values[index] for index in selected_indices])

    if not feature_rows:
        raise ValueError("GSE248835 normalized matrix contains no features")
    expression_rows = []
    for patient_index, patient in enumerate(split_rows):
        expression_rows.append([
            patient["patient_id_pseudonym"],
            patient["response_label"],
            patient["geo_sample_id"],
            patient["matrix_sample_column"],
            *[feature_rows[feature_index][patient_index] for feature_index in range(len(feature_ids))],
        ])

    output_dir = output_root / "GSE248835"
    matrix_out = output_dir / "axi_cel_labeled_normalized_expression.csv.gz"
    write_gzip_csv(
        matrix_out,
        ["patient_id_pseudonym", "response_label", "geo_sample_id", "matrix_sample_column", *feature_ids],
        expression_rows,
    )

    splits = stratified_patient_splits(
        split_rows,
        roles=["train", "internal_validation", "held_out_test"],
        proportions=[0.7, 0.15, 0.15],
        seed=SEED,
    )
    split_path = output_dir / "patient_split_manifest.csv"
    split_report = write_split_manifest(
        split_path,
        split_rows,
        splits,
        "GSE248835_ZUMA7_axi_cel",
        extra_fields=["geo_sample_id", "matrix_sample_column", "study_endpoint"],
    )

    source_sha = sha256_file(source)
    crosswalk_sha = sha256_file(crosswalk_path)
    return {
        "status": "PASS",
        "assay": "pretreatment tumor NanoString PanCancer IO360 / lymphoma panel",
        "source_file": str(source.relative_to(root)),
        "source_sha256": source_sha,
        "crosswalk_file": str(crosswalk_path.relative_to(root)),
        "crosswalk_sha256": crosswalk_sha,
        "matrix_sample_count": len(matrix_sample_ids),
        "crosswalk_sample_count": len(crosswalk),
        "eligible_axi_cel_patient_count": len(split_rows),
        "excluded_soc_comparator_count": sum(
            row.get("treatment_arm") == "Standard of Care Chemotherapy" for row in crosswalk
        ),
        "excluded_unclassified_axi_cel_count": sum(
            row.get("endpoint_label_axi_cel") == "unclassified" for row in crosswalk
        ),
        "feature_count": len(feature_ids),
        "normalization": "author-normalized NanoString values preserved unchanged; no additional scaling or cross-sample fitting",
        "expression_matrix": str(matrix_out.relative_to(output_root)),
        "expression_matrix_sha256": sha256_file(matrix_out),
        "split_manifest": str(split_path.relative_to(output_root)),
        "split_manifest_sha256": sha256_file(split_path),
        "split_report": split_report,
        "clinical_validation_claimed": False,
        "model_ready": False,
        "model_readiness_reason": (
            "This is a small, single-trial, assay-specific exploratory matrix. "
            "No model has been fitted or externally validated; the held-out split is internal to ZUMA-7."
        ),
        "notes": [
            "Only pretreatment axi-cel samples with explicit Ongoing/Others endpoint labels are included.",
            "Six axi-cel Missing labels and all 122 standard-of-care samples are excluded from this axi-cel response target.",
            "Do not merge NanoString features with cfRNA or PBMC scRNA-seq features.",
            "The existing HLA/CAR/antigen design predictor does not consume this feature schema directly.",
        ],
    }


def process_gse267097_if_available(root: Path, output_root: Path) -> dict[str, Any]:
    """Skip the optional multi-gigabyte raw archive cleanly in lightweight PR intake runs."""
    raw_archive = root / "data/raw/GSE267097/GSE267097_RAW.tar"
    metadata = root / "data/raw/GSE267097/GSE267097_GEO_metadata.tsv.gz"
    if not raw_archive.exists():
        return {
            "status": "SKIPPED_RAW_ARCHIVE_NOT_DOWNLOADED",
            "model_ready": False,
            "metadata_present": metadata.exists(),
            "raw_archive_present": False,
            "note": (
                "The optional 10x archive was not requested in this run. "
                "Patient-level pseudobulk preprocessing is not performed from metadata alone. "
                "Re-run intake with --include-gse267097-raw-tar to complete this assay."
            ),
        }
    return process_gse267097(root, output_root)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("real-data-intake-output"))
    parser.add_argument("--output-root", type=Path, default=None)
    args = parser.parse_args()
    root = args.root.resolve()
    output_root = (args.output_root or root / "data/processed/model_ready").resolve()
    output_root.mkdir(parents=True, exist_ok=True)

    report: dict[str, Any] = {
        "schema_version": 1,
        "product": "CellForge",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "random_seed": SEED,
        "assay_separation_policy": "cfRNA, PBMC scRNA-seq, and tumor NanoString are kept as separate assays; no cross-assay feature concatenation",
        "cohorts": {},
    }
    report["cohorts"]["GSE325315"] = process_gse325315(root, output_root)
    report["cohorts"]["GSE267097"] = process_gse267097_if_available(root, output_root)
    report["cohorts"]["GSE248835"] = process_gse248835(root, output_root)
    cohort_statuses = [item.get("status") for item in report["cohorts"].values()]
    partial_only_due_to_optional_archive = (
        report["cohorts"]["GSE325315"].get("status") == "PASS"
        and report["cohorts"]["GSE267097"].get("status") == "SKIPPED_RAW_ARCHIVE_NOT_DOWNLOADED"
    )
    gse248835_result = report["cohorts"]["GSE248835"]
    report["candidate_cohorts"] = {
        "GSE248835": {
            "status": gse248835_result.get("status"),
            "model_ready": gse248835_result.get("model_ready", False),
            "patient_count": gse248835_result.get("eligible_axi_cel_patient_count"),
            "feature_count": gse248835_result.get("feature_count"),
            "split_report": gse248835_result.get("split_report"),
            "note": "The GEO sample-to-matrix-to-endpoint crosswalk and separate NanoString preprocessing are complete. This is an exploratory within-trial split, not independent validation; no model has been fitted.",
        }
    }
    report["overall"] = {
        "status": "PASS" if all(status == "PASS" for status in cohort_statuses) else ("PARTIAL" if partial_only_due_to_optional_archive else "FAIL"),
        "eligible_assays_preprocessed_separately": all(
            report["cohorts"][name].get("status") == "PASS" for name in ("GSE325315", "GSE248835")
        ),
        "optional_gse267097_raw_archive_downloaded": report["cohorts"]["GSE267097"].get("status") != "SKIPPED_RAW_ARCHIVE_NOT_DOWNLOADED",
        "patient_level_splits_created": all(
            item.get("split_report", {}).get("all_patients_assigned_once", False)
            for item in report["cohorts"].values()
        ),
        "any_patient_level_splits_created": any(
            item.get("split_report", {}).get("all_patients_assigned_once", False)
            for item in report["cohorts"].values()
        ),
        "patient_level_split_status_by_cohort": {
            name: {
                "created": item.get("split_report", {}).get("all_patients_assigned_once", False),
                "split_counts": item.get("split_report", {}).get("split_counts", {}),
            }
            for name, item in report["cohorts"].items()
        },
        "clinical_validation_claimed": False,
        "model_training_approval": "NOT_GRANTED_BY_PREPROCESSING_ALONE",
        "remaining_gates": [
            "complete 10x scRNA-seq archive download and GSE267097 pseudobulk preprocessing",
            "independent biological/model validation and calibration",
            "dataset license and governance review before redistribution or product use",
            "prespecified endpoint and product-stratified error analysis",
        ],
    }
    json_path = output_root / "PREPROCESSING_REPORT.json"
    markdown_path = output_root / "PREPROCESSING_REPORT.md"
    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    markdown_path.write_text(
        "# CellForge real-cohort preprocessing report\n\n"
        f"Generated (UTC): {report['generated_at_utc']}\n\n"
        "\x60\x60\x60json\n" + json.dumps(report, indent=2, ensure_ascii=False) + "\n\x60\x60\x60\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "report": str(json_path),
        "overall": report["overall"],
        "cohorts": {
            name: {
                "status": item.get("status"),
                "patients": item.get("patient_count"),
                "features": item.get("feature_count", item.get("feature_count_gene_expression")),
            }
            for name, item in report["cohorts"].items()
        },
    }, indent=2))
    return 0 if report["overall"]["status"] in {"PASS", "PARTIAL"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
