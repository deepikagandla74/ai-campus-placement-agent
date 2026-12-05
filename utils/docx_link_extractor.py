"""
DOCX Hyperlink Extractor (utils/docx_link_extractor.py)
=======================================================
Extracts both display labels (e.g., "GitHub", "Portfolio") and their underlying
hyperlink targets from DOCX XML relationships, filtering out unsafe schemes
such as javascript:, vbscript:, data:, or file: (#1283).
"""

import urllib.parse
import xml.etree.ElementTree as ET
import zipfile
from typing import Any, Dict, List

SAFE_SCHEMES = {"http", "https", "mailto"}


def is_safe_link(url: str) -> bool:
    if not url or not isinstance(url, str):
        return False
    parsed = urllib.parse.urlparse(url.strip())
    return parsed.scheme.lower() in SAFE_SCHEMES and bool(parsed.netloc or parsed.path)


def extract_docx_links(docx_path: str) -> Dict[str, Any]:
    """
    Parses word/_rels/document.xml.rels and word/document.xml inside a DOCX
    archive to collect safe hyperlinks alongside their visible anchor text.
    """
    rel_map: Dict[str, str] = {}
    extracted: List[Dict[str, str]] = []
    ignored_unsafe: List[str] = []

    with zipfile.ZipFile(docx_path, "r") as zf:
        if "word/_rels/document.xml.rels" in zf.namelist():
            rels_xml = zf.read("word/_rels/document.xml.rels")
            rels_root = ET.fromstring(rels_xml)
            for rel in rels_root:
                r_id = rel.attrib.get("Id", "")
                target = rel.attrib.get("Target", "")
                if r_id and target:
                    rel_map[r_id] = target

        if "word/document.xml" in zf.namelist():
            doc_xml = zf.read("word/document.xml")
            doc_root = ET.fromstring(doc_xml)
            r_ns = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
            for elem in doc_root.iter():
                if elem.tag.endswith("hyperlink"):
                    r_id = elem.attrib.get(r_ns, "")
                    target = rel_map.get(r_id, "")
                    label = "".join(elem.itertext()).strip()
                    if not target:
                        continue
                    if is_safe_link(target):
                        extracted.append({
                            "label": label or target,
                            "url": target,
                        })
                    else:
                        ignored_unsafe.append(target)

    return {
        "success": True,
        "links": extracted,
        "total_links": len(extracted),
        "ignored_unsafe_count": len(ignored_unsafe),
    }
