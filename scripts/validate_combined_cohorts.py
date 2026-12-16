#!/usr/bin/env python3
"""Validate real and synthetic cohort files without pooling rows or identities."""
from __future__ import annotations
import csv
import hashlib
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]

def sha(path:Path)->str:
    return hashlib.sha256(path.read_bytes()).hexdigest()

def read_csv(path:Path):
    with path.open("r",encoding="utf-8-sig",newline="") as handle:
        reader=csv.DictReader(handle)
        return list(reader.fieldnames or []),list(reader)

def main()->int:
    real_dir=ROOT/"data/real/JCI207142_WRS"
    report=json.loads((real_dir/"validation_report.json").read_text(encoding="utf-8"))
    csv_path=real_dir/"JCI207142_WRS_patient_level.csv"
    source_path=real_dir/"JCI207142.sdval.xlsx"
    _,real_rows=read_csv(csv_path)
    if not source_path.is_file() or source_path.stat().st_size!=report["source"]["bytes"]:
        raise ValueError("Original JCI supporting workbook is missing or has the wrong size")
    if sha(source_path)!=report["source"]["sha256"]:
        raise ValueError("Original JCI XLSX SHA-256 mismatch")
    if len(real_rows)!=41 or report["record_count"]!=41 or sha(csv_path)!=report["derived_csv"]["sha256"]:
        raise ValueError("JCI curated 41-row CSV count/hash mismatch")
    if any(r["clinical_use"]!="false" for r in real_rows):
        raise ValueError("JCI rows must remain research-only")
    if report["source_row_keys_are_publisher_patient_ids"] is not False:
        raise ValueError("JCI identity limitation was removed")
    synthetic_dir=ROOT/"data/synthetic"
    synthetic_path=synthetic_dir/"synthetic_patients.csv"
    manifest=json.loads((synthetic_dir/"manifest.json").read_text(encoding="utf-8"))
    headers,synthetic_rows=read_csv(synthetic_path)
    if len(synthetic_rows)!=300 or manifest["rows"]!=300 or sha(synthetic_path)!=manifest["sha256"]:
        raise ValueError("Synthetic dataset manifest/count/hash mismatch")
    if manifest["synthetic_only"] is not True or manifest["clinical_use"] is not False:
        raise ValueError("Synthetic provenance/use flags are invalid")
    if "Neurological_Toxicity" not in headers:
        raise ValueError("Synthetic binary neurological field is missing")
    if any(r["Neurological_Toxicity"] not in {"0","1"} for r in synthetic_rows):
        raise ValueError("Synthetic neurological field must remain binary")
    if any("WRS" in col.upper() or "IL6" in col.upper() for col in headers):
        raise ValueError("Synthetic dataset must not imply measured WRS/IL-6")
    _,catalog=read_csv(ROOT/"data/combined/cohort_catalog.csv")
    by_id={r["cohort_id"]:r for r in catalog}
    required={"JCI207142-WRS","GSE325315","CELLFORGE-SYNTHETIC-CAR-T-300"}
    if not required.issubset(by_id):
        raise ValueError("Combined cohort catalog is missing a core dataset")
    if by_id["JCI207142-WRS"]["source_type"]!="real" or by_id["CELLFORGE-SYNTHETIC-CAR-T-300"]["source_type"]!="synthetic":
        raise ValueError("Real and synthetic cohorts are not separately labelled")
    if "no publisher patient id crosswalk" not in by_id["JCI207142-WRS"]["identity_linkage"].lower():
        raise ValueError("JCI missing patient-ID crosswalk limitation is not explicit")
    result={
        "status":"PASS","clinical_use":False,"real_jci207142_rows":len(real_rows),
        "synthetic_rows":len(synthetic_rows),"catalog_cohorts":len(catalog),
        "real_and_synthetic_rows_pooled":False,"jci_identity_crosswalk_present":False,
        "synthetic_neurotoxicity_mapped_to_icans_grade":False,
        "jci_source_sha256":report["source"]["sha256"],"jci_curated_sha256":sha(csv_path),
        "synthetic_sha256":sha(synthetic_path),
    }
    print(json.dumps(result,indent=2,sort_keys=True))
    return 0

if __name__=="__main__":
    raise SystemExit(main())
