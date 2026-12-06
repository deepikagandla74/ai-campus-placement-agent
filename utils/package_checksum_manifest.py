"""
Downloadable Package Checksum Manifest (utils/package_checksum_manifest.py)
===========================================================================
Generates a SHA-256 manifest listing each file, byte size, and checksum
inside a downloadable data package, plus verification helpers and user
instructions (#1276).
"""

import hashlib
from typing import Any, Dict, List


def build_checksum_manifest(files: Dict[str, bytes]) -> Dict[str, Any]:
    entries: List[Dict[str, Any]] = []
    for filename in sorted(files.keys()):
        data = files[filename]
        digest = hashlib.sha256(data).hexdigest()
        entries.append({
            "filename": filename,
            "size_bytes": len(data),
            "sha256": digest,
        })

    return {
        "algorithm": "SHA-256",
        "total_files": len(entries),
        "files": entries,
        "verification_instructions": (
            "Run `sha256sum <filename>` (Linux/macOS) or `Get-FileHash <filename> -Algorithm SHA256` "
            "(Windows PowerShell) and compare the output with the `sha256` field in this manifest."
        ),
    }


def verify_package_against_manifest(files: Dict[str, bytes], manifest: Dict[str, Any]) -> bool:
    expected = {item["filename"]: item["sha256"] for item in manifest.get("files", [])}
    if set(files.keys()) != set(expected.keys()):
        return False
    for name, data in files.items():
        if hashlib.sha256(data).hexdigest() != expected[name]:
            return False
    return True
