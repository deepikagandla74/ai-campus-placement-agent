"""
Dependency License Manifest Generator (scripts/generate_license_manifest.py)
==========================================================================
Generates a sorted list of installed Python dependencies and their licenses
using importlib.metadata so CI can surface license additions or changes (#1315).
"""

import importlib.metadata
from typing import Dict, List


def collect_dependency_licenses() -> List[Dict[str, str]]:
    entries: List[Dict[str, str]] = []
    for dist in importlib.metadata.distributions():
        name = dist.metadata.get("Name", "unknown")
        version = dist.version
        license_name = dist.metadata.get("License") or "Unknown"
        entries.append({
            "name": name,
            "version": version,
            "license": license_name.strip(),
        })
    entries.sort(key=lambda x: x["name"].lower())
    return entries
