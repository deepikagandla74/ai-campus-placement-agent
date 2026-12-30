"""Secure-coding practice helper covering OWASP Top 10 checks."""
from __future__ import annotations

from typing import Dict, List


OWASP_CHECKS: Dict[str, str] = {
    "injection": "Use parameterized queries instead of string concatenation.",
    "broken_auth": "Hash passwords with bcrypt/argon2 and enforce session rotation.",
    "xss": "Escape untrusted HTML output and enable a strict CSP.",
    "ssrf": "Validate and allowlist outbound destination hosts.",
}


def review_owasp_topic(topic: str) -> Dict[str, object]:
    key = topic.strip().lower()
    if key in OWASP_CHECKS:
        return {"topic": key, "guidance": OWASP_CHECKS[key], "found": True}
    return {"topic": key, "available_topics": sorted(OWASP_CHECKS), "found": False}
