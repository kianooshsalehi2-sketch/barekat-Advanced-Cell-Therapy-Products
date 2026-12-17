#!/usr/bin/env python3
"""Repeat public cohort intake twice and assert source hashes/schema/count reproducibility."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

from validate_real_immune_cohort import (
    download_sources,
    prepare_external,
    prepare_primary,
    SOURCE_PATHS,
)


def inspect_round(directory: Path) -> dict:
    hashes = download_sources(directory)
    primary_X, primary_y, primary_info = prepare_primary(
        directory / SOURCE_PATHS["primary_features"]
    )
    external_reports = {}
    for include_pathway in (False, True):
        _, external_y, external_info = prepare_external(
            directory / SOURCE_PATHS["external_cell_frequency"],
            directory / SOURCE_PATHS["external_group_abundance"],
            directory / SOURCE_PATHS["external_myeloid_pathways"],
            list(primary_X.columns),
            include_pathway,
        )
        external_reports[str(include_pathway)] = {
            "analysis_rows": external_info["analysis_rows"],
            "class_counts": external_info["class_counts"],
            "unique_patient_ids": external_info["unique_patient_ids"],
            "label_count": int(len(external_y)),
            "feature_count": len(external_info["features"]),
        }
    return {
        "source_hashes": hashes,
        "primary": {
            "analysis_rows": primary_info["analysis_rows"],
            "class_counts": primary_info["class_counts"],
            "unique_patient_ids": primary_info["unique_patient_ids"],
            "feature_count": int(primary_X.shape[1]),
            "label_count": int(len(primary_y)),
        },
        "external": external_reports,
    }


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="cellforge-intake-round-1-") as first:
        with tempfile.TemporaryDirectory(prefix="cellforge-intake-round-2-") as second:
            result_1 = inspect_round(Path(first))
            result_2 = inspect_round(Path(second))
    if result_1 != result_2:
        raise SystemExit(
            "FAIL: repeated real-data intake hashes/schema/counts changed\n"
            + json.dumps({"round_1": result_1, "round_2": result_2}, indent=2)
        )
    print(json.dumps({
        "status": "PASS",
        "repeated_download_rounds": 2,
        "source_hashes_identical": True,
        "primary_schema_and_counts_identical": True,
        "external_schema_and_counts_identical": True,
        "source_files": result_1["source_hashes"],
        "primary": result_1["primary"],
        "external": result_1["external"],
    }, indent=2))


if __name__ == "__main__":
    main()
