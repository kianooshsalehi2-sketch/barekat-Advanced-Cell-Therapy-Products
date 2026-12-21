"""Encrypt/decrypt database backup artifacts with CellForge's configured PHI provider."""

from __future__ import annotations

import argparse
import hashlib
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from barekat_cell_therapy.core.config import get_settings  # noqa: E402
from barekat_cell_therapy.core.crypto import (  # noqa: E402
    decrypt_object_bytes,
    encrypt_object_bytes,
)
from barekat_cell_therapy.core.storage import validate_object_key  # noqa: E402


def _atomic_write_private(path: Path, payload: bytes) -> None:
    path = path.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
    descriptor = os.open(path, flags, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(path, 0o600)
    except Exception:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def transform_backup(action: str, source: Path, destination: Path, object_key: str) -> dict:
    settings = get_settings()
    if not settings.phi_encryption_enabled:
        raise RuntimeError("PHI_ENCRYPTION_ENABLED must be true for backup encryption")
    validate_object_key(object_key)

    plaintext_or_ciphertext = source.read_bytes()
    if action == "encrypt":
        output = encrypt_object_bytes(plaintext_or_ciphertext, object_key)
    elif action == "decrypt":
        output = decrypt_object_bytes(plaintext_or_ciphertext, object_key)
    else:
        raise ValueError("Action must be encrypt or decrypt")

    _atomic_write_private(destination, output)
    return {
        "action": action,
        "input_bytes": len(plaintext_or_ciphertext),
        "output_bytes": len(output),
        "output_sha256": hashlib.sha256(output).hexdigest(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("encrypt", "decrypt"))
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("object_key", help="Authenticated object identifier used as AES-GCM AAD")
    args = parser.parse_args()

    result = transform_backup(args.action, args.source, args.destination, args.object_key)
    print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
