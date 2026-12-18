#!/usr/bin/env python3
"""Reconcile public GEO sample/patient identifiers and outcomes for CellForge.

This step deliberately aggregates GSE267097 at patient level; cells are not
independent patients. It never imputes or guesses clinical labels.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import re
import tarfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def read_tsv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for row in rows:
            w.writerow(row)


def parse_characteristics(value: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for item in (value or "").split("|"):
        key, sep, val = item.partition(":")
        if sep:
            out[key.strip().lower()] = val.strip()
    return out


def reconcile_gse325315(root: Path) -> dict[str, Any]:
    raw = root / "data/raw/GSE325315/GSE325315_counts_raw_cart_paper.csv.gz"
    manifest_path = root / "data/interim/GSE325315/geo_sample_manifest.tsv"
    if not raw.exists() or not manifest_path.exists():
        return {"status": "BLOCKED_MISSING_SOURCE_FILE"}

    with gzip.open(raw, "rt", encoding="utf-8-sig", errors="replace", newline="") as f:
        header = next(csv.reader(f))
    if not header or header[0].strip().lower() not in {"gene_id", "gene", "feature_id"}:
        raise ValueError(f"Unexpected GSE325315 matrix first column: {header[:3]}")
    matrix_samples = [x.strip().lower() for x in header[1:]]

    samples = read_tsv(manifest_path)
    crosswalk: list[dict[str, Any]] = []
    errors: list[str] = []
    seen_subjects: set[str] = set()
    for sample in samples:
        title = sample.get("title", "")
        subject_match = re.search(r"subject\s*:\s*([A-Za-z0-9_-]+)", title, re.I)
        subject = subject_match.group(1).lower() if subject_match else ""
        chars = parse_characteristics(sample.get("characteristics", ""))
        response = chars.get("response", "").upper()
        batch_raw = chars.get("batch", "")
        cohort_match = re.search(r"cohort\s*(\d+)", batch_raw, re.I)
        cohort = f"Cohort {cohort_match.group(1)}" if cohort_match else ""
        if not subject:
            errors.append(f"{sample.get('geo_sample_id')}: no subject ID in GEO title")
        if response not in {"R", "NR"}:
            errors.append(f"{sample.get('geo_sample_id')}: unsupported/missing response {response!r}")
        if not cohort:
            errors.append(f"{sample.get('geo_sample_id')}: missing cohort/batch")
        if subject in seen_subjects:
            errors.append(f"duplicate subject identifier: {subject}")
        seen_subjects.add(subject)
        crosswalk.append({
            "matrix_column": subject,
            "subject_id_pseudonym": subject,
            "geo_sample_id": sample.get("geo_sample_id", ""),
            "response_label": response,
            "cohort": cohort,
            "tissue": chars.get("tissue", sample.get("source_name_ch1", "")),
            "source_title": title,
        })

    crosswalk_subjects = [x["matrix_column"] for x in crosswalk]
    matrix_set, crosswalk_set = set(matrix_samples), set(crosswalk_subjects)
    missing_crosswalk = sorted(matrix_set - crosswalk_set)
    extra_crosswalk = sorted(crosswalk_set - matrix_set)
    if missing_crosswalk:
        errors.append(f"matrix columns without GEO subject crosswalk: {len(missing_crosswalk)}")
    if extra_crosswalk:
        errors.append(f"GEO subject IDs absent from count matrix: {len(extra_crosswalk)}")
    if len(matrix_samples) != len(set(matrix_samples)):
        errors.append("duplicate matrix sample columns")
    if len(crosswalk_subjects) != len(set(crosswalk_subjects)):
        errors.append("duplicate subject IDs in sample manifest")

    by_subject = {x["matrix_column"]: x for x in crosswalk}
    ordered = [by_subject[x] for x in matrix_samples if x in by_subject]
    out = root / "data/processed/GSE325315/patient_outcome_crosswalk.csv"
    write_csv(out, ordered, ["matrix_column", "subject_id_pseudonym", "geo_sample_id", "response_label", "cohort", "tissue", "source_title"])
    response_counts = Counter(x["response_label"] for x in ordered)
    cohort_counts = Counter(x["cohort"] for x in ordered)
    cohort_response = Counter((x["cohort"], x["response_label"]) for x in ordered)
    confirmed = (
        not errors and len(samples) == 91 and len(matrix_samples) == 91
        and response_counts.keys() == {"R", "NR"}
    )
    return {
        "status": "PASS" if confirmed else "FAIL",
        "mapping_confirmed": confirmed,
        "assay": "pretreatment plasma cfRNA count matrix",
        "matrix_sample_columns": len(matrix_samples),
        "geo_sample_records": len(samples),
        "unique_subject_ids": len(seen_subjects),
        "matched_matrix_columns": len(ordered),
        "unmatched_matrix_columns": missing_crosswalk,
        "extra_geo_subject_ids": extra_crosswalk,
        "response_counts_patient_level": dict(response_counts),
        "cohort_counts": dict(cohort_counts),
        "cohort_response_counts": {f"{k[0]}|{k[1]}": v for k, v in cohort_response.items()},
        "crosswalk_file": str(out.relative_to(root)),
        "crosswalk_sha256": sha256_file(out),
        "endpoint_definition": "GEO sample-level response characteristic (R/NR); corresponds to the study's one-year PET response definition/latest available follow-up as described in the publication.",
        "split_note": "Publication describes Cohorts 1+2 as discovery and Cohort 3 as independent validation within the same study; preserve this split and do not randomly split individual rows across cohorts.",
        "errors": errors,
    }


def reconcile_gse267097(root: Path) -> dict[str, Any]:
    metadata_path = root / "data/raw/GSE267097/GSE267097_GEO_metadata.tsv.gz"
    filelist_path = root / "data/raw/GSE267097/filelist.txt"
    soft_manifest_path = root / "data/interim/GSE267097/geo_sample_manifest.tsv"
    if not metadata_path.exists() or not filelist_path.exists() or not soft_manifest_path.exists():
        return {"status": "BLOCKED_MISSING_SOURCE_FILE"}

    with gzip.open(metadata_path, "rt", encoding="utf-8-sig", errors="replace", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    if not rows:
        raise ValueError("GSE267097 metadata table is empty")

    patient_rows = [r for r in rows if (r.get("status") or "").strip().lower() == "patient"]
    healthy_rows = [r for r in rows if (r.get("status") or "").strip().lower() == "healthy"]
    groups: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in patient_rows:
        patient_id = (row.get("Patient_ID") or "").strip()
        if patient_id:
            groups[patient_id].append(row)

    errors: list[str] = []
    crosswalk: list[dict[str, Any]] = []
    for patient_id, group in sorted(groups.items()):
        def unique_values(field: str) -> set[str]:
            return {(r.get(field) or "").strip() for r in group}
        response = unique_values("response_1m_or_3m")
        product = unique_values("Product")
        car_type = unique_values("CART_Type")
        patient_alias = unique_values("Patient")
        status = unique_values("status")
        if len(response) != 1 or next(iter(response), "") not in {"R", "NR"}:
            errors.append(f"{patient_id}: response_1m_or_3m is missing/discordant: {sorted(response)}")
        if len(product) != 1:
            errors.append(f"{patient_id}: Product is discordant: {sorted(product)}")
        if len(car_type) != 1:
            errors.append(f"{patient_id}: CART_Type is discordant: {sorted(car_type)}")
        if len(patient_alias) != 1 or len(status) != 1 or status != {"Patient"}:
            errors.append(f"{patient_id}: patient alias/status is discordant")
        response_3m = unique_values("response_3m")
        libraries = {(r.get("Library") or "").strip() for r in group if (r.get("Library") or "").strip()}
        crosswalk.append({
            "patient_id_pseudonym": patient_id,
            "source_patient_alias": next(iter(patient_alias), ""),
            "response_label": next(iter(response), ""),
            "response_label_field": "response_1m_or_3m",
            "response_3m_source_values": "|".join(sorted(response_3m)),
            "product": next(iter(product), ""),
            "car_costimulation": next(iter(car_type), ""),
            "cell_count": len(group),
            "library_count": len(libraries),
            "libraries": "|".join(sorted(libraries)),
        })

    alias_to_patient: dict[str, set[str]] = defaultdict(set)
    for r in patient_rows:
        alias_to_patient[(r.get("Patient") or "").strip()].add((r.get("Patient_ID") or "").strip())
    alias_collisions = {k: sorted(v) for k, v in alias_to_patient.items() if k and len(v) != 1}
    if alias_collisions:
        errors.append(f"Patient alias to Patient_ID is not one-to-one for {len(alias_collisions)} aliases")

    # GEO filelist.txt is tab-delimited; the first field contains 'File' or 'Archive'.
    with filelist_path.open("r", encoding="utf-8-sig", newline="") as f:
        listing = list(csv.reader(f, delimiter="\t"))
    file_entries = [r[1] for r in listing[1:] if len(r) > 1 and r[0].strip().lower() == "file"]
    archive_entries = [r for r in listing[1:] if r and r[0].strip().lower() == "archive"]
    file_inventory = {
        "filelist_file_entries": len(file_entries),
        "distinct_filelist_gsm_ids": len({x.split("_", 1)[0] for x in file_entries}),
        "matrix_mtx_files": sum("matrix.mtx" in x for x in file_entries),
        "barcodes_files": sum("barcodes.tsv" in x for x in file_entries),
        "features_files": sum("features.tsv" in x for x in file_entries),
        "cell_to_patient_files": sum("cell2patient" in x.lower() for x in file_entries),
        "feature_reference_files": sum("feature_ref" in x.lower() for x in file_entries),
        "archive_inventory": [
            {"name": r[1], "reported_bytes": int(r[3]) if len(r) > 3 and r[3].isdigit() else None}
            for r in archive_entries
        ],
    }
    inventory_out = root / "data/interim/GSE267097/file_inventory.txt"
    inventory_out.parent.mkdir(parents=True, exist_ok=True)
    inventory_out.write_text("\n".join(file_entries) + ("\n" if file_entries else ""), encoding="utf-8")

    raw_archive = root / "data/raw/GSE267097/GSE267097_RAW.tar"
    archive_audit: dict[str, Any] = {"status": "NOT_DOWNLOADED"}
    if raw_archive.exists():
        expected = set(file_entries)
        try:
            with tarfile.open(raw_archive, "r:") as tar:
                members = [m for m in tar.getmembers() if m.isfile()]
            basenames = {PurePosixPath(m.name).name for m in members}
            missing = sorted(expected - basenames)
            extra = sorted(basenames - expected)
            archive_audit = {
                "status": "PASS" if not missing else "FAIL",
                "archive_bytes": raw_archive.stat().st_size,
                "archive_sha256": sha256_file(raw_archive),
                "archive_file_members": len(members),
                "filelist_entries": len(expected),
                "filelist_members_missing_from_archive": missing,
                "archive_members_not_in_filelist_count": len(extra),
                "archive_members_not_in_filelist_preview": extra[:20],
            }
            if missing:
                errors.append(f"{len(missing)} filelist entries absent from raw TAR archive")
        except (OSError, tarfile.TarError) as exc:
            archive_audit = {"status": "INVALID_ARCHIVE", "error": str(exc)}
            errors.append(f"GSE267097 raw TAR invalid: {exc}")

    soft_samples = read_tsv(soft_manifest_path)
    patient_label_counts = Counter(x["response_label"] for x in crosswalk)
    product_counts = Counter(x["product"] for x in crosswalk)
    response3_unknown_cells = sum((r.get("response_3m") or "").strip() in {"", "???"} for r in patient_rows)
    all_patients = {(r.get("Patient_ID") or "").strip() for r in rows if (r.get("Patient_ID") or "").strip()}
    all_aliases = {(r.get("Patient") or "").strip() for r in rows if (r.get("Patient") or "").strip()}
    out = root / "data/processed/GSE267097/patient_outcome_crosswalk.csv"
    write_csv(out, crosswalk, ["patient_id_pseudonym", "source_patient_alias", "response_label", "response_label_field", "response_3m_source_values", "product", "car_costimulation", "cell_count", "library_count", "libraries"])

    confirmed = (
        not errors and len(patient_rows) == 91246 and len(groups) == 57
        and patient_label_counts == Counter({"R": 42, "NR": 15})
        and not alias_collisions
    )
    return {
        "status": "PASS" if confirmed else "FAIL",
        "patient_outcome_mapping_confirmed": confirmed,
        "assay": "single-cell RNA-seq of pretreatment peripheral blood and CAR-T infusion products",
        "annotated_cell_rows_total": len(rows),
        "patient_cell_rows": len(patient_rows),
        "healthy_control_cell_rows": len(healthy_rows),
        "unique_patient_ids_all_records": len(all_patients),
        "unique_patient_aliases_all_records": len(all_aliases),
        "unique_treated_patients": len(groups),
        "unique_GEO_sample_records": len(soft_samples),
        "patient_level_response_counts": dict(patient_label_counts),
        "patient_level_product_counts": dict(product_counts),
        "patients_with_unreported_response_3m_cell_rows": response3_unknown_cells,
        "primary_endpoint_field": "response_1m_or_3m",
        "primary_endpoint_note": "Use this source field as the cohort-provided composite response label. Do not silently substitute response_3m; that field contains '???' entries for some patient cells.",
        "patient_crosswalk_file": str(out.relative_to(root)),
        "patient_crosswalk_sha256": sha256_file(out),
        "file_inventory": file_inventory,
        "raw_archive_audit": archive_audit,
        "cell_level_rows_are_not_independent_patients": True,
        "errors": errors,
    }


def reconcile_gse248835(root: Path) -> dict[str, Any]:
    """Build a reproducible 1:1 GSM/title/matrix/endpoint crosswalk for ZUMA-7."""
    manifest = root / "data/interim/GSE248835/geo_sample_manifest.tsv"
    matrix = root / "data/raw/GSE248835/GSE248835_Normalized_data.csv.gz"
    if not manifest.exists() or not matrix.exists():
        return {
            "status": "BLOCKED_MISSING_SOURCE_FILE",
            "sample_records": 0,
            "patient_outcome_mapping_confirmed": False,
            "errors": ["GSE248835 sample manifest or normalized matrix is missing"],
        }

    rows = read_tsv(manifest)
    with gzip.open(matrix, "rt", encoding="utf-8-sig", errors="replace", newline="") as handle:
        reader = csv.reader(handle)
        try:
            header = next(reader)
        except StopIteration:
            return {
                "status": "FAIL",
                "sample_records": len(rows),
                "patient_outcome_mapping_confirmed": False,
                "errors": ["GSE248835 normalized matrix is empty"],
            }

    matrix_columns = [value.strip() for value in header[1:]]
    metadata_titles = [(row.get("title") or "").strip() for row in rows]
    gsm_ids = [(row.get("geo_sample_id") or "").strip() for row in rows]
    errors: list[str] = []
    if len(set(matrix_columns)) != len(matrix_columns):
        errors.append("GSE248835 matrix contains duplicate sample columns")
    if len(set(metadata_titles)) != len(metadata_titles):
        errors.append("GSE248835 GEO sample titles are not unique")
    if len(set(gsm_ids)) != len(gsm_ids):
        errors.append("GSE248835 GEO sample accessions are not unique")
    missing_from_matrix = sorted(set(metadata_titles) - set(matrix_columns))
    missing_from_metadata = sorted(set(matrix_columns) - set(metadata_titles))
    if missing_from_matrix:
        errors.append(f"{len(missing_from_matrix)} GEO sample titles are absent from matrix columns")
    if missing_from_metadata:
        errors.append(f"{len(missing_from_metadata)} matrix columns lack GEO sample metadata")

    arm_counts: Counter[str] = Counter()
    axi_response_counts: Counter[str] = Counter()
    crosswalk: list[dict[str, Any]] = []
    patient_keys: set[str] = set()
    for row in rows:
        title = (row.get("title") or "").strip()
        gsm = (row.get("geo_sample_id") or "").strip()
        char = parse_characteristics(row.get("characteristics", ""))
        arm = char.get("treatment arm", "")
        visit = char.get("visit", "")
        group = char.get("ongoing_2grps", "")
        detail = char.get("ongoing.response", "")
        if not title or not gsm or not arm or not visit or not group:
            errors.append(f"{gsm or title or 'unknown sample'}: missing title/GSM/arm/visit/response group")
            continue
        if arm not in {"Axicabtagene Ciloleucel", "Standard of Care Chemotherapy"}:
            errors.append(f"{gsm}: unrecognized treatment arm {arm!r}")
        if visit.lower() != "screening":
            errors.append(f"{gsm}: expected pretreatment Screening sample, found {visit!r}")
        if arm == "Axicabtagene Ciloleucel" and group not in {"Ongoing", "Others", "Missing"}:
            errors.append(f"{gsm}: unrecognized axi-cel endpoint group {group!r}")

        patient_key = title.rsplit("_", 1)[0] if "_" in title else title
        if patient_key in patient_keys:
            errors.append(f"{gsm}: duplicate patient/sample key derived from matrix title")
        patient_keys.add(patient_key)
        arm_counts[arm] += 1
        if arm == "Axicabtagene Ciloleucel":
            axi_response_counts[group] += 1

        if arm != "Axicabtagene Ciloleucel":
            endpoint = "not_applicable_soc_comparator"
            eligible = False
        elif group == "Ongoing":
            endpoint = "sustained_response"
            eligible = True
        elif group == "Others":
            endpoint = "treatment_failure"
            eligible = True
        else:
            endpoint = "unclassified"
            eligible = False

        crosswalk.append({
            "patient_id_pseudonym": hashlib.sha256(
                f"GSE248835|{patient_key}".encode("utf-8")
            ).hexdigest()[:20],
            "geo_sample_id": gsm,
            "matrix_sample_column": title,
            "treatment_arm": arm,
            "visit": visit,
            "response_group_ongoing_2grps": group,
            "response_detail_ongoing_response": detail,
            "endpoint_label_axi_cel": endpoint,
            "eligible_for_axi_cel_response_analysis": str(eligible).lower(),
            "baseline_tumor_burden_spd": char.get("baseline tumor burden (spd)", ""),
            "cell_of_origin": char.get("cell of origin", ""),
            "duration_of_response_months": char.get("duration.of.response.months", ""),
            "duration_of_response_event": char.get("duration.of.response.event", ""),
            "event_free_survival_months": char.get("event.free.survival.months", ""),
            "event_free_survival_event": char.get("event.free.survival.event", ""),
            "grade3_crs": char.get("grade3_crs", ""),
            "grade3_ne": char.get("grade3_ne", ""),
        })

    if len(rows) == 256:
        expected_arms = Counter({
            "Axicabtagene Ciloleucel": 134,
            "Standard of Care Chemotherapy": 122,
        })
        expected_axi_groups = Counter({"Ongoing": 58, "Others": 70, "Missing": 6})
        if arm_counts != expected_arms:
            errors.append(f"Treatment arm counts differ from GEO study design: {dict(arm_counts)}")
        if axi_response_counts != expected_axi_groups:
            errors.append(f"Axi-cel endpoint counts differ from published groups: {dict(axi_response_counts)}")

    out = root / "data/processed/GSE248835/patient_outcome_crosswalk.csv"
    write_csv(
        out,
        crosswalk,
        [
            "patient_id_pseudonym", "geo_sample_id", "matrix_sample_column",
            "treatment_arm", "visit", "response_group_ongoing_2grps",
            "response_detail_ongoing_response", "endpoint_label_axi_cel",
            "eligible_for_axi_cel_response_analysis", "baseline_tumor_burden_spd",
            "cell_of_origin", "duration_of_response_months", "duration_of_response_event",
            "event_free_survival_months", "event_free_survival_event", "grade3_crs", "grade3_ne",
        ],
    )
    mapping_confirmed = (
        not errors
        and len(rows) == len(matrix_columns)
        and len(crosswalk) == len(rows)
        and len(patient_keys) == len(rows)
        and not missing_from_matrix
        and not missing_from_metadata
    )
    return {
        "status": "PASS" if mapping_confirmed else "FAIL",
        "patient_outcome_mapping_confirmed": mapping_confirmed,
        "assay": "pretreatment tumor NanoString PanCancer IO360 / lymphoma panel",
        "matrix_sample_columns": len(matrix_columns),
        "geo_sample_records": len(rows),
        "unique_patient_keys": len(patient_keys),
        "matched_matrix_columns": len(matrix_columns) - len(missing_from_metadata),
        "unmatched_matrix_columns": missing_from_metadata,
        "unmatched_geo_titles": missing_from_matrix,
        "treatment_arm_counts": dict(arm_counts),
        "axi_cel_response_group_counts": dict(axi_response_counts),
        "axi_cel_eligible_labeled_patients": sum(
            value for key, value in axi_response_counts.items() if key in {"Ongoing", "Others"}
        ),
        "axi_cel_unclassified_patients": axi_response_counts.get("Missing", 0),
        "primary_endpoint_field": "ongoing_2grps",
        "endpoint_definition": (
            "For the axi-cel arm only: Ongoing maps to sustained_response; "
            "Others maps to treatment_failure; Missing remains unclassified. "
            "Standard-of-care samples are retained as a separate comparator and are not "
            "included in the CAR-T response target."
        ),
        "patient_crosswalk_file": str(out.relative_to(root)),
        "patient_crosswalk_sha256": sha256_file(out),
        "model_ready": False,
        "model_ready_reason": (
            "The sample/outcome mapping is reconciled, but assay-specific modeling, "
            "patient-level statistical analysis, clinical endpoint review, external validation, "
            "and license/governance approval remain separate gates."
        ),
        "errors": errors,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", type=Path, default=Path("real-data-intake-output"))
    args = ap.parse_args()
    root = args.root.resolve()
    result = {
        "schema_version": 1,
        "product": "CellForge",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "cohorts": {
            "GSE325315": reconcile_gse325315(root),
            "GSE267097": reconcile_gse267097(root),
            "GSE248835": reconcile_gse248835(root),
        },
    }
    result["overall"] = {
        "all_patient_outcome_mappings_confirmed": all(
            c.get("mapping_confirmed", c.get("patient_outcome_mapping_confirmed", False))
            for c in result["cohorts"].values()
        ),
        "both_cohort_mappings_pass": all(result["cohorts"][name].get("status") == "PASS" for name in ("GSE325315", "GSE267097")),
        "candidate_cohort_mappings_confirmed": result["cohorts"]["GSE248835"].get("patient_outcome_mapping_confirmed", False),
        "candidate_cohort_status": result["cohorts"]["GSE248835"].get("status"),
        "errors": {name: c.get("errors", []) for name, c in result["cohorts"].items()},
        "model_training_approval": "NOT_GRANTED_BY_INTAKE_ALONE",
        "reason": "Crosswalk and QC are now explicit, but assay-specific preprocessing, patient-level split design, independent model validation and license/governance review remain separate gates. Never pool cfRNA and single-cell expression matrices directly.",
    }
    out_json = root / "reconciliation_report.json"
    out_json.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    md = [
        "# CellForge patient/sample and outcome reconciliation",
        "",
        f"Generated (UTC): {result['generated_at_utc']}",
        "",
        "## GSE325315",
        "",
        json.dumps(result["cohorts"]["GSE325315"], indent=2, ensure_ascii=False),
        "",
        "## GSE267097",
        "",
        json.dumps(result["cohorts"]["GSE267097"], indent=2, ensure_ascii=False),
        "",
        "## Overall",
        "",
        json.dumps(result["overall"], indent=2, ensure_ascii=False),
        "",
    ]
    (root / "RECONCILIATION_REPORT.md").write_text("\n".join(md), encoding="utf-8")
    print(json.dumps({
        "report": str(out_json),
        "cohorts": {
            k: {
                "status": v.get("status"),
                "mapped_patients": v.get("unique_subject_ids", v.get("unique_treated_patients")),
            }
            for k, v in result["cohorts"].items()
        },
        "overall": result["overall"],
    }, indent=2))
    return 0 if result["overall"]["both_cohort_mappings_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
