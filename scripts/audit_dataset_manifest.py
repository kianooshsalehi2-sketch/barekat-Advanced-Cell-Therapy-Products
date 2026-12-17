#!/usr/bin/env python3
"""Audit data_in_repository claims against files in the checked-out repository."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from barekat_cell_therapy.data.manifest import audit_candidate_manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=Path("."))
    parser.add_argument(
        "--manifest",
        type=Path,
        default=Path("data/real/candidate_studies.json"),
    )
    args = parser.parse_args()

    manifest_path = args.repo_root / args.manifest
    if not manifest_path.is_file():
        print(f"Manifest not found: {manifest_path}", file=sys.stderr)
        return 2

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    report = audit_candidate_manifest(manifest, repo_root=args.repo_root)
    for result in report["results"]:
        state = "PASS" if result["consistent"] else "FAIL"
        print(
            f"{state} [{result['accession']}] "
            f"declared={result['declared_data_in_repository']} "
            f"tracked={result['tracked_file_count']}/{result['declared_file_count']} "
            f"missing={result['missing_file_count']}"
        )
        for issue in result["issues"]:
            print(f"  - {issue}")
    print(
        f"\nDataset manifest: "
        f"{'CONSISTENT' if report['all_consistent'] else 'INCONSISTENT'} "
        f"({report['candidate_count']} candidates)"
    )
    return 0 if report["all_consistent"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
