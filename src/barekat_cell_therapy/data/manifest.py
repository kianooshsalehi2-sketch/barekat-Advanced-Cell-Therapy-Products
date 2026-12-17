"""Verify that the real-data inventory matches files tracked in the repository."""

from __future__ import annotations

import hashlib
from pathlib import Path, PurePosixPath
from typing import Any


def _collect_data_paths(value: Any) -> set[str]:
    """Collect repository-relative data file paths recorded anywhere in a candidate."""
    paths: set[str] = set()
    if isinstance(value, dict):
        for nested in value.values():
            paths.update(_collect_data_paths(nested))
    elif isinstance(value, list):
        for nested in value:
            paths.update(_collect_data_paths(nested))
    elif isinstance(value, str) and value.startswith("data/"):
        candidate = PurePosixPath(value)
        if candidate.parts and candidate.parts[0] == "data" and candidate.suffix:
            if ".." not in candidate.parts:
                paths.add(candidate.as_posix())
    return paths


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def audit_candidate_manifest(manifest: dict[str, Any], repo_root: str | Path = ".") -> dict[str, Any]:
    """Check each data_in_repository flag against actual files in the checked-out Git tree.

    The flag means that payload files are present in this repository revision. A URL or a
    historical download record alone is not proof that the payload is checked in.
    """
    candidates = manifest.get("candidates")
    if not isinstance(candidates, list):
        raise ValueError("candidate_studies.json must contain a 'candidates' array")

    root = Path(repo_root).resolve()
    results: list[dict[str, Any]] = []
    errors: list[str] = []

    for candidate in candidates:
        accession = str(candidate.get("accession", "<unknown>"))
        declared_present = candidate.get("data_in_repository")
        if not isinstance(declared_present, bool):
            errors.append(f"{accession}: data_in_repository must be a boolean")
            continue

        declared_paths = sorted(_collect_data_paths(candidate))
        existing_paths: list[str] = []
        missing_paths: list[str] = []
        for relative in declared_paths:
            full_path = (root / relative).resolve()
            if root not in full_path.parents:
                errors.append(f"{accession}: unsafe path in manifest: {relative}")
                continue
            if full_path.is_file():
                existing_paths.append(relative)
            else:
                missing_paths.append(relative)

        mismatches: list[str] = []
        if declared_present and not declared_paths:
            mismatches.append("flag is true but no repository-relative data files are declared")
        if declared_present and missing_paths:
            mismatches.append(f"{len(missing_paths)} declared file(s) are missing")
        if not declared_present and existing_paths:
            mismatches.append(f"flag is false but {len(existing_paths)} declared file(s) exist")

        # Verify SHA-256 values for downloaded payloads that are actually present.
        for item in candidate.get("downloaded_files", []):
            if not isinstance(item, dict):
                continue
            relative = item.get("file")
            expected = item.get("sha256")
            if not isinstance(relative, str) or not isinstance(expected, str):
                continue
            full_path = (root / relative).resolve()
            if root in full_path.parents and full_path.is_file():
                actual = _sha256(full_path)
                if actual.lower() != expected.lower():
                    mismatches.append(f"SHA-256 mismatch: {relative}")

        if mismatches:
            errors.extend(f"{accession}: {message}" for message in mismatches)

        results.append(
            {
                "accession": accession,
                "declared_data_in_repository": declared_present,
                "declared_file_count": len(declared_paths),
                "tracked_file_count": len(existing_paths),
                "missing_file_count": len(missing_paths),
                "missing_files": missing_paths,
                "consistent": not mismatches,
                "issues": mismatches,
            }
        )

    return {
        "candidate_count": len(candidates),
        "all_consistent": not errors,
        "results": results,
        "errors": errors,
    }
