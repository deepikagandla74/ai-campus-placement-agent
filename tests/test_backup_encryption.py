"""
Tests for encrypted database backups (Issue #1272).
"""
import os
import sys
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.backup_encryption import (
    BackupDecryptionError,
    decrypt_backup_bytes,
    encrypt_backup_bytes,
)


def test_encrypt_and_decrypt_backup_roundtrip():
    raw = b"SQLite format 3\x00student_records"
    encrypted = encrypt_backup_bytes(raw, key="example-backup-key")
    assert encrypted.startswith(b"ENCv1:")
    assert raw not in encrypted

    decrypted = decrypt_backup_bytes(encrypted, key="example-backup-key")
    assert decrypted == raw


def test_decrypt_with_wrong_or_missing_key_raises_clear_error():
    encrypted = encrypt_backup_bytes(b"secret-db", key="correct-key")

    with pytest.raises(BackupDecryptionError, match="Invalid backup encryption key"):
        decrypt_backup_bytes(encrypted, key="wrong-key")

    with pytest.raises(BackupDecryptionError, match="BACKUP_ENCRYPTION_KEY"):
        decrypt_backup_bytes(encrypted, key="")
