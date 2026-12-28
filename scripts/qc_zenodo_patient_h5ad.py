#!/usr/bin/env python3
"""Verify and QC the public CAR-T Atlas patient-level H5AD using obs metadata only.

The compressed Zenodo payload and its decompressed H5AD are temporary. Only
aggregate QC and hashes are written to the output directory. Patient IDs are
transient in-memory keys and are never emitted, hashed, or persisted.
"""
from __future__ import annotations

import collections
import gzip
import hashlib
import json
import shutil
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

RECORD_API = "https://zenodo.org/api/records/22903018"
TARGET_FILENAME = "Python_scVI_adata_big_V4_state4.h5ad.gz"
USER_AGENT = "CellForge-Patient-H5AD-QC/1.0 (metadata-only research validation)"
CHUNK_BYTES = 8 * 1024 * 1024
OBS_CHUNK_ROWS = 4096
MAX_OBS_ROWS = 5_000_000
MAX_PATIENTS = 10_000
MAX_SAMPLES_PER_PATIENT = 100
MAX_CATEGORIES = 200
MAX_VALUE_CHARS = 512
MAX_PATIENT_ID_CHARS = 256
MIN_FREE_DISK_BYTES = 2 * 1024**3
MIN_START_FREE_DISK_BYTES = 12 * 1024**3
MAX_COMPRESSED_BYTES = 5 * 1024**3
MAX_UNCOMPRESSED_BYTES = 40 * 1024**3

REQUIRED_FIELDS = {
    "patient_id": ("normpatientname",),
    "timepoint": ("timepointranges",),
    "status": ("status",),
}
OPTIONAL_FIELDS = {
    "antigen_source": ("antigen",),
    "stimulated": ("stimulated",),
    "response": ("maxresponse",),
    "icans": ("icansgraderange",),
    "crs": ("crsgraderange",),
    "study": ("origident",),
    "sex": ("sex",),
    "age_range": ("agerange",),
    "age": ("age",),
    "person_source_general": ("personsourcegeneral",),
    "person_source_specific": ("personsourcespecific",),
    "scfv": ("scfv",),
    "car_construct": ("carconstruct",),
    "product_norm": ("productnorm",),
    "cell_type": ("manualcelltypeannotationhigh",),
}
PATIENT_CONSISTENCY_FIELDS = (
    "study", "sex", "age_range", "age", "response", "person_source_general",
    "person_source_specific", "scfv", "car_construct", "icans", "crs",
)
SOURCE_WORKFLOW_REQUIRED_FIELDS = (
    "patient_id", "timepoint", "status", "antigen_source", "stimulated",
    "response", "icans", "crs", "study", "sex", "age_range", "age",
    "person_source_general", "person_source_specific", "scfv",
    "car_construct", "product_norm", "cell_type",
)
MODEL_AGE_EXCLUSIONS = {"20-40", "<20"}
MODEL_RESPONSE_LEVELS = {"cr", "nr"}
EXPECTED_SOURCE_CHECKS = {
    "descriptive_patients": 53,
    "descriptive_infusion_products": 54,
    "descriptive_cells": 83791,
    "model_patients": 52,
    "model_infusion_products": 53,
    "model_cells": 76855,
}

def normalize(value: Any) -> str:
    import re
    return re.sub(r"[^a-z0-9]", "", str(value).lower())

def clean_text(value: Any, *, max_chars: int = MAX_VALUE_CHARS) -> str:
    if isinstance(value, bytes):
        value = value.decode("utf-8", errors="replace")
    if hasattr(value, "item"):
        try:
            value = value.item()
        except Exception:
            pass
    if value is None:
        return ""
    text = str(value).strip()
    if text.lower() in {"", "nan", "none", "<na>", "null"}:
        return ""
    if len(text) > max_chars:
        raise RuntimeError(
            f"Metadata value exceeds the configured {max_chars}-character limit."
        )
    return text


def _validate_zenodo_https_url(url: str) -> str:
    parsed = urllib.parse.urlsplit(url)
    host = (parsed.hostname or "").lower()
    if (
        parsed.scheme != "https"
        or not host
        or not (host == "zenodo.org" or host.endswith(".zenodo.org"))
        or parsed.username
        or parsed.password
    ):
        raise RuntimeError("Zenodo source URL must be HTTPS on the zenodo.org domain.")
    return url


def http_open(url: str, timeout: int = 120):
    _validate_zenodo_https_url(url)
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json,application/octet-stream,*/*;q=0.5",
            "Accept-Encoding": "identity",
        },
    )
    response = urllib.request.urlopen(request, timeout=timeout)
    final_url = _validate_zenodo_https_url(response.geturl())
    if not final_url:
        response.close()
        raise RuntimeError("Zenodo response URL validation failed.")
    return response

def fetch_record() -> tuple[dict[str, Any], dict[str, Any]]:
    with http_open(RECORD_API, timeout=60) as response:
        payload = response.read(10 * 1024 * 1024 + 1)
    if len(payload) > 10 * 1024 * 1024:
        raise RuntimeError("Zenodo record metadata exceeded the 10 MiB safety limit.")
    record = json.loads(payload.decode("utf-8"))
    metadata = record.get("metadata", {})
    matches = [
        item for item in record.get("files", [])
        if isinstance(item, dict) and item.get("key") == TARGET_FILENAME
    ]
    if len(matches) != 1:
        raise RuntimeError(
            f"Expected exactly one {TARGET_FILENAME} in Zenodo record; found {len(matches)}."
        )
    item = matches[0]
    links = item.get("links", {})
    url = links.get("self") or links.get("download")
    if not url:
        raise RuntimeError("Zenodo did not provide a direct file URL.")
    size = int(item.get("size", 0) or 0)
    checksum = str(item.get("checksum") or "")
    if size <= 0 or not checksum.startswith("md5:"):
        raise RuntimeError("Zenodo file inventory omitted a valid size or MD5 checksum.")
    if size > MAX_COMPRESSED_BYTES:
        raise RuntimeError(
            f"Zenodo archive exceeds the {MAX_COMPRESSED_BYTES:,}-byte compressed-file limit."
        )
    _validate_zenodo_https_url(url)
    license_info = metadata.get("license") or {}
    record_summary = {
        "record_id": record.get("id"),
        "doi": metadata.get("doi"),
        "title": metadata.get("title"),
        "publication_date": metadata.get("publication_date"),
        "access_right": metadata.get("access_right"),
        "license_id": license_info.get("id") if isinstance(license_info, dict) else None,
        "file_name": TARGET_FILENAME,
        "expected_bytes": size,
        "expected_md5": checksum.split(":", 1)[1],
        "download_url_host": urllib.parse.urlsplit(url).hostname,
        "redistribution_performed": False,
    }
    return record_summary, {"url": url, "size": size, "md5": checksum.split(":", 1)[1]}

class _HashingReader:
    """Hash and byte-limit compressed bytes while gzip reads the HTTP response."""

    def __init__(self, response: Any, expected_size: int) -> None:
        self.response = response
        self.expected_size = expected_size
        self.md5 = hashlib.md5()
        self.sha256 = hashlib.sha256()
        self.bytes_read = 0

    def read(self, size: int = -1) -> bytes:
        if self.bytes_read >= self.expected_size:
            extra = self.response.read(1)
            if extra:
                raise RuntimeError("Zenodo response exceeded its declared compressed byte size.")
            return b""
        requested = CHUNK_BYTES if size is None or size < 0 else min(size, CHUNK_BYTES)
        # Read at most one byte beyond the declared size to detect a lying server
        # without allowing an unbounded response body into memory.
        requested = min(requested, self.expected_size - self.bytes_read + 1)
        chunk = self.response.read(requested)
        if chunk:
            if self.bytes_read + len(chunk) > self.expected_size:
                raise RuntimeError("Zenodo response exceeded its declared compressed byte size.")
            self.bytes_read += len(chunk)
            self.md5.update(chunk)
            self.sha256.update(chunk)
            if self.bytes_read and self.bytes_read % (256 * 1024 * 1024) < CHUNK_BYTES:
                print(f"Downloaded {self.bytes_read:,} compressed bytes.")
        return chunk


def download_decompress_and_verify(
    url: str,
    expected_size: int,
    expected_md5: str,
    h5ad_path: Path,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Stream Zenodo gzip to disk, hashing the compressed bytes without staging the archive."""
    compressed_bytes = 0
    uncompressed_bytes = 0
    uncompressed_sha256 = hashlib.sha256()
    with http_open(url, timeout=180) as response:
        status = getattr(response, "status", 200)
        if status != 200:
            raise RuntimeError(f"Zenodo full-file download expected HTTP 200, got {status}.")
        hashed_source = _HashingReader(response, expected_size)
        with gzip.GzipFile(fileobj=hashed_source, mode="rb") as source, h5ad_path.open("wb") as target:
            while True:
                chunk = source.read(CHUNK_BYTES)
                if not chunk:
                    break
                uncompressed_bytes += len(chunk)
                if uncompressed_bytes > MAX_UNCOMPRESSED_BYTES:
                    raise RuntimeError(
                        f"Uncompressed H5AD exceeded the {MAX_UNCOMPRESSED_BYTES:,}-byte safety limit."
                    )
                if shutil.disk_usage(h5ad_path.parent).free < MIN_FREE_DISK_BYTES:
                    raise RuntimeError(
                        "Free disk space fell below the 2 GiB safety reserve during decompression."
                    )
                uncompressed_sha256.update(chunk)
                target.write(chunk)
        compressed_bytes = hashed_source.bytes_read

    actual_md5 = hashed_source.md5.hexdigest()
    if compressed_bytes != expected_size:
        raise RuntimeError(
            f"Zenodo archive size mismatch: downloaded {compressed_bytes}, expected {expected_size}."
        )
    if actual_md5.lower() != expected_md5.lower():
        raise RuntimeError(
            f"Zenodo MD5 mismatch: downloaded {actual_md5}, expected {expected_md5}."
        )
    compressed_verification = {
        "downloaded_bytes": compressed_bytes,
        "md5": actual_md5,
        "sha256": hashed_source.sha256.hexdigest(),
        "md5_matches_zenodo": True,
    }
    decompressed_verification = {
        "uncompressed_bytes": uncompressed_bytes,
        "uncompressed_sha256": uncompressed_sha256.hexdigest(),
    }
    return compressed_verification, decompressed_verification

def _decode_h5_column(
    obs: Any,
    field: str,
    start: int,
    stop: int,
    h5py: Any,
    categories_cache: dict[str, list[str]],
) -> list[str]:
    node = obs[field]
    is_patient_id = normalize(field) in {"normpatientname", "patientid", "subjectid"}
    max_chars = MAX_PATIENT_ID_CHARS if is_patient_id else MAX_VALUE_CHARS
    if isinstance(node, h5py.Group) and "codes" in node and "categories" in node:
        codes = node["codes"][start:stop]
        if field not in categories_cache:
            category_node = node["categories"]
            category_count = int(category_node.shape[0])
            if category_count > MAX_CATEGORIES:
                raise RuntimeError(f"Category cardinality for {field} exceeded the safety limit.")
            if h5py.check_string_dtype(category_node.dtype) is not None:
                categories = category_node.asstr()[:]
            else:
                categories = category_node[:]
            categories_cache[field] = [
                clean_text(value, max_chars=max_chars) for value in categories
            ]
        categories = categories_cache[field]
        return [
            categories[int(code)] if int(code) >= 0 and int(code) < len(categories) else ""
            for code in codes
        ]
    if isinstance(node, h5py.Dataset):
        values = (
            node.asstr()[start:stop]
            if h5py.check_string_dtype(node.dtype) is not None
            else node[start:stop]
        )
        return [clean_text(value, max_chars=max_chars) for value in values]
    raise RuntimeError(f"Unsupported AnnData obs encoding for metadata field {field}.")

def resolve_fields(obs: Any) -> dict[str, str | None]:
    fields = list(obs.keys())
    normalized = {normalize(field): field for field in fields}
    result: dict[str, str | None] = {}
    for logical, aliases in {**REQUIRED_FIELDS, **OPTIONAL_FIELDS}.items():
        result[logical] = next((normalized[a] for a in aliases if a in normalized), None)
    return result

def _add_distinct_value(values: set[str], value: str, *, maximum: int = 2) -> None:
    """Retain only enough distinct values to detect inconsistency, not attacker cardinality."""
    if value in values:
        return
    if len(values) < maximum:
        values.add(value)


def _empty_patient() -> dict[str, Any]:
    return {
        "consistent": {field: set() for field in PATIENT_CONSISTENCY_FIELDS},
        "icans": set(),
        "crs": set(),
        "response": set(),
        "sex": set(),
        "age_range": set(),
        "age": set(),
        "study": set(),
        "samples": set(),
        "n_cells": 0,
        "iac_present": False,
    }

def _dist(values: collections.Counter[str]) -> dict[str, int]:
    return {key: values[key] for key in sorted(values) if key}

def summarize_h5ad(path: Path) -> dict[str, Any]:
    import h5py

    if not h5py.is_hdf5(path):
        raise RuntimeError("Decompressed payload is not a valid HDF5/AnnData file.")
    base_patients: dict[str, dict[str, Any]] = {}
    composition_patients: dict[str, dict[str, Any]] = {}
    total_rows = 0
    base_cells = 0
    base_missing_ids = 0
    composition_cells = 0
    with h5py.File(path, "r") as atlas:
        if "obs" not in atlas:
            raise RuntimeError("AnnData file has no /obs group.")
        obs = atlas["obs"]
        field_map = resolve_fields(obs)
        # Copy field names while the HDF5 file is open; h5py group handles
        # become invalid as soon as the file context manager exits.
        field_names = list(obs.keys())
        for required in ("patient_id", "timepoint", "status"):
            if field_map.get(required) is None:
                raise RuntimeError(f"Required source metadata field is missing: {required}.")
        patient_node = obs[field_map["patient_id"]]
        patient_count_node = (
            patient_node["codes"] if isinstance(patient_node, h5py.Group) else patient_node
        )
        total_rows = int(patient_count_node.shape[0])
        if total_rows > MAX_OBS_ROWS:
            raise RuntimeError(f"AnnData obs rows exceed bounded limit ({MAX_OBS_ROWS}).")
        category_cache: dict[str, list[str]] = {}
        for start in range(0, total_rows, OBS_CHUNK_ROWS):
            stop = min(start + OBS_CHUNK_ROWS, total_rows)
            columns = {
                logical: _decode_h5_column(obs, actual, start, stop, h5py, category_cache)
                for logical, actual in field_map.items() if actual is not None
            }
            for row in range(stop - start):
                value = {logical: values[row] for logical, values in columns.items()}
                patient_id = value.get("patient_id", "")
                timepoint = value.get("timepoint", "").strip().lower()
                status = value.get("status", "").strip().lower()
                if not patient_id:
                    if timepoint == "infusion_product" and status == "disease":
                        base_missing_ids += 1
                    continue
                base_filter = timepoint == "infusion_product" and status == "disease"
                if base_filter:
                    base_cells += 1
                    patient = base_patients.get(patient_id)
                    if patient is None:
                        if len(base_patients) >= MAX_PATIENTS:
                            raise RuntimeError("Base cohort exceeded the patient safety limit.")
                        patient = _empty_patient()
                        base_patients[patient_id] = patient
                    patient["n_cells"] += 1
                    for logical in PATIENT_CONSISTENCY_FIELDS:
                        current = value.get(logical, "")
                        if current:
                            _add_distinct_value(patient["consistent"][logical], current)
                    for logical in ("icans", "crs", "response", "sex", "age_range", "age", "study"):
                        current = value.get(logical, "")
                        if current:
                            _add_distinct_value(patient[logical], current)
                    if value.get("cell_type", "").strip().lower() == "monocyte-like t cells":
                        patient["iac_present"] = True
                composition_filter = (
                    base_filter
                    and value.get("antigen_source", "").strip().lower() == "blood"
                    and value.get("stimulated", "").strip().lower() == "no"
                    and value.get("age_range", "") not in MODEL_AGE_EXCLUSIONS
                    and value.get("response", "").strip().lower() in MODEL_RESPONSE_LEVELS
                )
                if composition_filter:
                    composition_cells += 1
                    patient = composition_patients.get(patient_id)
                    if patient is None:
                        if len(composition_patients) >= MAX_PATIENTS:
                            raise RuntimeError("Composition cohort exceeded the patient safety limit.")
                        patient = _empty_patient()
                        composition_patients[patient_id] = patient
                    patient["n_cells"] += 1
                    for logical in ("sex", "age_range", "age", "response", "study"):
                        current = value.get(logical, "")
                        if current:
                            patient[logical].add(current)
                    product_norm = value.get("product_norm", "")
                    if product_norm:
                        patient["samples"].add(product_norm)
    missing_fields = [name for name, actual in field_map.items() if actual is None]
    base_missing_fields = {
        logical: sum(1 for patient in base_patients.values()
                    if not patient["consistent"].get(logical))
        for logical in PATIENT_CONSISTENCY_FIELDS
        if field_map.get(logical) is not None
    }
    base_conflicts = {
        logical: sum(1 for patient in base_patients.values()
                    if len(patient["consistent"].get(logical, set())) > 1)
        for logical in PATIENT_CONSISTENCY_FIELDS
        if field_map.get(logical) is not None
    }
    base_conflict_patients = sum(
        1 for patient in base_patients.values()
        if any(len(values) > 1 for values in patient["consistent"].values())
    )
    icans_distribution = collections.Counter()
    crs_distribution = collections.Counter()
    response_distribution = collections.Counter()
    for patient in base_patients.values():
        for key, counter in (("icans", icans_distribution), ("crs", crs_distribution),
                             ("response", response_distribution)):
            values = patient[key]
            if len(values) == 1:
                counter[next(iter(values))] += 1
            elif not values:
                counter["<missing>"] += 1
            else:
                counter["<conflict>"] += 1
    comp_valid = {
        pid: p for pid, p in composition_patients.items()
        if all(len(p[field]) == 1 for field in ("sex", "age_range", "age", "response", "study"))
        and p["samples"]
    }
    study_support: dict[str, dict[str, set[str]]] = {}
    for patient in comp_valid.values():
        study = next(iter(patient["study"]))
        study_support.setdefault(study, {"sex": set(), "response": set()})
        study_support[study]["sex"].add(next(iter(patient["sex"])))
        study_support[study]["response"].add(next(iter(patient["response"])).upper())
    eligible_studies = sorted(
        study for study, support in study_support.items()
        if len(support["sex"]) == 2 and support["response"] >= {"CR", "NR"}
    )
    model_patients = {
        pid: patient for pid, patient in comp_valid.items()
        if next(iter(patient["study"])) in eligible_studies
    }
    model_ip_count = sum(len(patient["samples"]) for patient in model_patients.values())
    descriptive_ip_count = sum(len(patient["samples"]) for patient in comp_valid.values())
    model_cell_count = sum(patient["n_cells"] for patient in model_patients.values())
    descriptive_cell_count = sum(patient["n_cells"] for patient in comp_valid.values())
    expected_actual = {
        "descriptive_patients": len(comp_valid),
        "descriptive_infusion_products": descriptive_ip_count,
        "descriptive_cells": descriptive_cell_count,
        "model_patients": len(model_patients),
        "model_infusion_products": model_ip_count,
        "model_cells": model_cell_count,
    }
    source_reproduction = {
        key: {
            "expected": expected,
            "observed": expected_actual.get(key),
            "matches": expected_actual.get(key) == expected,
        }
        for key, expected in EXPECTED_SOURCE_CHECKS.items()
    }
    all_reproduced = all(item["matches"] for item in source_reproduction.values())
    antigen_aliases = {
        "HER2": {"her2", "erbb2"},
        "EGFR": {"egfr"},
        "PD-L1": {"pdl1", "cd274"},
        "CD19": {"cd19"},
        "CD20": {"cd20", "ms4a1"},
        "BCMA": {"bcma", "tnfrsf17", "cd269"},
        "MUC1": {"muc1"},
        "CEA": {"cea", "ceacam5"},
    }
    hla_fields = [
        field for field in field_names
        if "hla" in normalize(field) and (
            "genotype" in normalize(field)
            or "allele" in normalize(field)
            or "dosage" in normalize(field)
        )
    ]
    direct_antigen_field_names = {
        antigen: [field for field in field_names if normalize(field) in aliases]
        for antigen, aliases in antigen_aliases.items()
    }
    direct_antigen_fields = {
        antigen: fields for antigen, fields in direct_antigen_field_names.items() if fields
    }
    date_timing_fields = [
        field for field in field_names
        if any(token in normalize(field) for token in (
            "responsedate", "responseassessmentdate", "responseday",
            "responsevisitdate", "icansonset", "crsonset", "toxicityonset",
        ))
    ]
    consistency_ok = base_conflict_patients == 0
    source_contract_missing_fields = [
        logical for logical in SOURCE_WORKFLOW_REQUIRED_FIELDS
        if field_map.get(logical) is None
    ]
    source_contract_present = not source_contract_missing_fields
    result = {
        "status": (
            "PASS"
            if (
                base_patients
                and not base_missing_ids
                and consistency_ok
                and source_contract_present
            )
            else "REVIEW"
        ),
        "source_workflow_contract": {
            "required_logical_fields": list(SOURCE_WORKFLOW_REQUIRED_FIELDS),
            "missing_required_logical_fields": source_contract_missing_fields,
            "all_required_fields_present": source_contract_present,
        },
        "data_grain": {
            "h5ad_obs_rows": total_rows,
            "base_filter": "Time_Point_Ranges=Infusion_Product AND STATUS=DISEASE",
            "base_filter_cell_rows": base_cells,
            "base_filter_unique_patients": len(base_patients),
            "base_filter_rows_missing_patient_id": base_missing_ids,
        },
        "source_field_map": field_map,
        "missing_source_fields": missing_fields,
        "base_patient_metadata_qc": {
            "consistency_conflict_patients": base_conflict_patients,
            "consistent_fields_conflict_counts": base_conflicts,
            "missing_patients_by_field": base_missing_fields,
            "ICANS_patient_distribution": _dist(icans_distribution),
            "CRS_patient_distribution": _dist(crs_distribution),
            "Max_Response_patient_distribution": _dist(response_distribution),
            "IAC_presence_patients": sum(1 for patient in base_patients.values() if patient["iac_present"]),
        },
        "composition_source_filter": {
            "filters": {
                "Antigen": "Blood",
                "Time_Point_Ranges": "Infusion_Product",
                "STATUS": "DISEASE",
                "Stimulated": "NO",
                "Max_Response": ["CR", "NR"],
                "Age_Range_excluded": sorted(MODEL_AGE_EXCLUSIONS),
            },
            "composition_filtered_cell_rows": composition_cells,
            "valid_patient_metadata_count": len(comp_valid),
            "model_eligible_studies": eligible_studies,
            "expected_source_analysis_reproduction": source_reproduction,
            "all_expected_counts_reproduced": all_reproduced,
        },
        "v2_feature_compatibility": {
            "eight_antigen_fields_by_header": direct_antigen_fields,
            "missing_antigen_headers": [name for name, fields in direct_antigen_field_names.items() if not fields],
            "hla_genotype_or_allele_fields": hla_fields,
            "response_field_present": field_map.get("response") is not None,
            "toxicity_fields_present": {
                "ICANS_Grade_Range": field_map.get("icans") is not None,
                "CRS_Grade_Range": field_map.get("crs") is not None,
            },
            "response_timing_fields_by_header": date_timing_fields,
            "response_timing_verified": bool(date_timing_fields),
            "note": "The source response category Max_Response has no assessment date in the documented linked workflow; sample timepoint Infusion_Product is not response assessment timing.",
        },
        "disclosure": {
            "patient_identifiers_written": False,
            "raw_patient_identifiers_hashed_or_exported": False,
            "expression_matrix_X_read": False,
            "raw_dataset_committed": False,
            "raw_dataset_redistributed": False,
            "patient_id_join_key_retained_after_process": False,
        },
    }
    result["base_patient_metadata_qc"]["metadata_consistency_pass"] = consistency_ok
    return result

def main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=Path("atlas-patient-qc-evidence"))
    args = parser.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    record, file_info = fetch_record()
    free_before = shutil.disk_usage(args.out_dir).free
    required_space = MIN_START_FREE_DISK_BYTES
    if free_before < required_space:
        raise RuntimeError(
            f"Insufficient free space before QC: {free_before:,}; "
            f"at least {required_space:,} bytes required to preserve the staging reserve."
        )
    temp_root = Path(tempfile.mkdtemp(prefix="cart-atlas-patient-qc-"))
    try:
        h5ad_path = temp_root / TARGET_FILENAME.removesuffix(".gz")
        print(
            "Zenodo source verified: "
            f"record={record.get('record_id')} size={file_info['size']:,} "
            f"license={record.get('license_id') or 'not declared'}"
        )
        archive_hashes, decompress_hashes = download_decompress_and_verify(
            file_info["url"], file_info["size"], file_info["md5"], h5ad_path
        )
        qc = summarize_h5ad(h5ad_path)
        qc["zenodo_record"] = record
        qc["compressed_archive_verification"] = archive_hashes
        qc["decompressed_h5ad_verification"] = decompress_hashes
        qc["execution"] = {
            "completed_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "temporary_files_removed_after_run": True,
            "free_disk_bytes_before_download": free_before,
            "free_disk_bytes_after_qc": shutil.disk_usage(args.out_dir).free,
            "pipeline": "streaming download + MD5/SHA-256 + gzip decompression + H5AD /obs-only QC",
        }
        (args.out_dir / "patient_level_qc.json").write_text(
            json.dumps(qc, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        report = [
            "# CAR-T Atlas patient-level data QC",
            "",
            f"- Result: **{qc['status']}**",
            f"- Zenodo file: {TARGET_FILENAME}",
            f"- Compressed bytes: {archive_hashes['downloaded_bytes']:,}",
            f"- Zenodo MD5 verified: {archive_hashes['md5_matches_zenodo']}",
            f"- Compressed SHA-256: {archive_hashes['sha256']}",
            f"- Decompressed bytes: {decompress_hashes['uncompressed_bytes']:,}",
            f"- Decompressed SHA-256: {decompress_hashes['uncompressed_sha256']}",
            f"- H5AD obs rows: {qc['data_grain']['h5ad_obs_rows']:,}",
            f"- Infusion-product disease cells: {qc['data_grain']['base_filter_cell_rows']:,}",
            f"- Unique patients in base filter: {qc['data_grain']['base_filter_unique_patients']:,}",
            f"- Missing patient IDs in base filter: {qc['data_grain']['base_filter_rows_missing_patient_id']:,}",
            f"- Patient metadata conflicts: {qc['base_patient_metadata_qc']['consistency_conflict_patients']:,}",
            f"- Composition subset cells: {qc['composition_source_filter']['composition_filtered_cell_rows']:,}",
            f"- Composition subset patients: {qc['composition_source_filter']['valid_patient_metadata_count']:,}",
            f"- Source expected cohort counts reproduced: {qc['composition_source_filter']['all_expected_counts_reproduced']}",
            f"- HLA genotype/allele fields: {', '.join(qc['v2_feature_compatibility']['hla_genotype_or_allele_fields']) or 'none found'}",
            f"- Antigen-named obs headers (header presence only): {', '.join(sorted(qc['v2_feature_compatibility']['eight_antigen_fields_by_header'])) or 'none found'}",
            f"- Response/timing date fields: {', '.join(qc['v2_feature_compatibility']['response_timing_fields_by_header']) or 'none found'}",
            "",
            "## Privacy and interpretation",
            "",
            "- No raw patient identifiers, identifier hashes, or patient-level rows are written to the QC artifact.",
            "- The expression matrix X is not read. Only selected /obs metadata columns are examined.",
            "- Max_Response is a response category; the linked source workflow does not document an assessment date.",
            "- Time_Point_Ranges=Infusion_Product denotes a sample timepoint, not response assessment timing.",
            "- Antigen-named headers are not proof of measured tumor surface-antigen percentages; the eight-antigen feature contract requires assay and unit verification.",
            "- This source dataset is not automatically compatible with the v2 eight-antigen + HLA dosage feature contract.",
            "- The dataset is not copied into the repository or redistributed.",
            "",
        ]
        (args.out_dir / "patient_level_qc.md").write_text("\n".join(report), encoding="utf-8")
        print(
            f"Patient-level QC generated: patients={qc['data_grain']['base_filter_unique_patients']}, "
            f"conflicting_metadata_patients={qc['base_patient_metadata_qc']['consistency_conflict_patients']}, "
            f"source_counts_reproduced={qc['composition_source_filter']['all_expected_counts_reproduced']}"
        )
    finally:
        shutil.rmtree(temp_root, ignore_errors=True)

if __name__ == "__main__":
    main()
