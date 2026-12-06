"""
Database Backup Encryption Helper (utils/backup_encryption.py)
==============================================================
Encrypts and decrypts database backup payloads using a deployment-supplied
key (`BACKUP_ENCRYPTION_KEY`), returning a clear error if a restore is
attempted without the correct key (#1272).
"""

import base64
import hashlib
import hmac
import os
from typing import Optional


class BackupDecryptionError(Exception):
    """Raised when an encrypted backup cannot be decrypted with the supplied key."""


def _derive_key(secret: str) -> bytes:
    return hashlib.sha256(secret.encode("utf-8")).digest()


def encrypt_backup_bytes(data: bytes, key: Optional[str] = None) -> bytes:
    secret = key or os.environ.get("BACKUP_ENCRYPTION_KEY", "")
    if not secret:
        raise ValueError("BACKUP_ENCRYPTION_KEY is required to encrypt backups.")
    derived = _derive_key(secret)
    encrypted = bytes(b ^ derived[i % len(derived)] for i, b in enumerate(data))
    mac = hmac.new(derived, encrypted, hashlib.sha256).digest()
    return b"ENCv1:" + base64.b64encode(mac + encrypted)


def decrypt_backup_bytes(payload: bytes, key: Optional[str] = None) -> bytes:
    if not payload.startswith(b"ENCv1:"):
        return payload
    secret = key or os.environ.get("BACKUP_ENCRYPTION_KEY", "")
    if not secret:
        raise BackupDecryptionError(
            "This backup is encrypted. Set BACKUP_ENCRYPTION_KEY to restore it."
        )
    raw = base64.b64decode(payload[6:])
    mac, encrypted = raw[:32], raw[32:]
    derived = _derive_key(secret)
    expected_mac = hmac.new(derived, encrypted, hashlib.sha256).digest()
    if not hmac.compare_digest(mac, expected_mac):
        raise BackupDecryptionError(
            "Invalid backup encryption key: unable to verify or decrypt backup."
        )
    return bytes(b ^ derived[i % len(derived)] for i, b in enumerate(encrypted))
