"""
Test Credential Scanner (scripts/check_test_credentials.py)
===========================================================
Scans test and sample files for patterns resembling real API keys, tokens,
or passwords, while allowing clearly marked fake example values (#1314).
"""

import re
from typing import Dict, List

CREDENTIAL_PATTERNS = [
    ("google_api_key", re.compile(r"AIza[0-9A-Za-z\-_]{35}")),
    ("openai_key", re.compile(r"sk-[A-Za-z0-9]{32,}")),
    ("github_pat", re.compile(r"ghp_[A-Za-z0-9]{36}")),
    ("aws_access_key", re.compile(r"AKIA[0-9A-Z]{16}")),
]

EXAMPLE_MARKERS = ("example", "dummy", "fake", "test-only", "placeholder")


def scan_text_for_credentials(content: str) -> List[Dict[str, str]]:
    findings: List[Dict[str, str]] = []
    for line_no, line in enumerate((content or "").splitlines(), start=1):
        low = line.lower()
        if any(marker in low for marker in EXAMPLE_MARKERS):
            continue
        for name, pattern in CREDENTIAL_PATTERNS:
            if pattern.search(line):
                findings.append({"line": str(line_no), "pattern": name})
    return findings
