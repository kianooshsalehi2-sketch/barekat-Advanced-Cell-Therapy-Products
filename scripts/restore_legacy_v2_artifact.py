#!/usr/bin/env python3
"""Restore the hash-verified historical v2 pickle from its archived base64 envelope.

This script only decodes bytes and verifies the SHA-256 digest. It does NOT
deserialize the pickle. Loading a pickle executes Python deserialization code;
only load it from this repository's trusted, hash-verified artifact source.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
from pathlib import Path

EXPECTED_SHA256 = "e33e18fdf7fe6405516a9f7cc100a069f464263d946f20aea7140cdec0894a60"
DEFAULT_SOURCE = Path("data/models/archive/response_predictor_v2.pkl.b64")
DEFAULT_OUTPUT = Path("data/models/archive/response_predictor_v2.pkl")


def restore_artifact(source: Path, output: Path, *, overwrite: bool = False) -> dict:
    if not source.is_file():
        raise FileNotFoundError(f"Archived v2 base64 envelope not found: {source}")
    if output.exists() and not overwrite:
        raise FileExistsError(f"Refusing to overwrite existing model artifact: {output}")

    encoded = "".join(source.read_text(encoding="ascii").split())
    try:
        model_bytes = base64.b64decode(encoded, validate=True)
    except (ValueError, base64.binascii.Error) as exc:
        raise ValueError("Archived model envelope is not valid base64") from exc

    actual_sha256 = hashlib.sha256(model_bytes).hexdigest()
    if actual_sha256 != EXPECTED_SHA256:
        raise ValueError(
            "Historical v2 model SHA-256 mismatch; refusing to write artifact. "
            f"Expected {EXPECTED_SHA256}, got {actual_sha256}"
        )

    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(output.name + ".tmp")
    temporary.write_bytes(model_bytes)
    temporary.replace(output)
    return {
        "output": str(output),
        "bytes": len(model_bytes),
        "sha256": actual_sha256,
        "expected_sha256": EXPECTED_SHA256,
        "hash_verified": True,
        "deserialized": False,
        "model_version": "v2",
        "model_status": "research_only",
        "clinical_use_allowed": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--force", action="store_true", help="Allow replacing an existing output file")
    args = parser.parse_args()
    result = restore_artifact(args.source, args.output, overwrite=args.force)
    print(
        f"Historical v2 artifact restored and hash verified: {result['output']} "
        f"({result['bytes']} bytes; sha256={result['sha256']})"
    )
    print("Status remains research_only; clinical use is not authorized.")


if __name__ == "__main__":
    main()
