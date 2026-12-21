"""Tests for encrypted backup transformation and file permissions."""

from pathlib import Path

from scripts.secure_backup import transform_backup


def test_backup_encrypt_decrypt_roundtrip_writes_private_files(tmp_path: Path):
    source = tmp_path / "source.dump"
    encrypted = tmp_path / "source.dump.enc"
    restored = tmp_path / "restored.dump"
    original = b"cellforge-test-backup\x00with-binary-content"
    source.write_bytes(original)

    encrypted_result = transform_backup(
        "encrypt",
        source,
        encrypted,
        "backups/test/cellforge.dump",
    )
    assert encrypted.is_file()
    assert encrypted.read_bytes() != original
    assert encrypted_result["output_sha256"]

    restored_result = transform_backup(
        "decrypt",
        encrypted,
        restored,
        "backups/test/cellforge.dump",
    )
    assert restored.read_bytes() == original
    assert restored_result["output_sha256"]

    assert (encrypted.stat().st_mode & 0o777) == 0o600
    assert (restored.stat().st_mode & 0o777) == 0o600
