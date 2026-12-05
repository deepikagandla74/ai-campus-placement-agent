"""
Safe Link Sanitizer (utils/link_sanitizer.py)
=============================================
Validates URLs in user-submitted or AI-generated content so only safe schemes
(`http`, `https`, `mailto`) are rendered as clickable links, while unsafe
schemes (`javascript:`, `vbscript:`, `data:`) are blocked or rendered as plain text (#1300).
"""

import re
import urllib.parse

ALLOWED_SCHEMES = {"http", "https", "mailto"}


def is_safe_display_url(url: str) -> bool:
    if not url or not isinstance(url, str):
        return False
    cleaned = url.strip()
    if cleaned.startswith(("/", "#")):
        return True
    parsed = urllib.parse.urlparse(cleaned)
    return parsed.scheme.lower() in ALLOWED_SCHEMES and bool(parsed.netloc or parsed.path)


def sanitize_markdown_links(text: str) -> str:
    """
    Replaces unsafe Markdown links `[label](unsafe:...)` with plain text `label`.
    """
    if not text:
        return ""

    def _replace(match: re.Match) -> str:
        label = match.group(1)
        url = match.group(2)
        if is_safe_display_url(url):
            return match.group(0)
        return label

    return re.sub(r"\[([^\]]+)\]\(([^)]+)\)", _replace, text)
