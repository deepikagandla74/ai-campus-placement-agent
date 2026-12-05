"""
Tests for DOCX hyperlink extraction and unsafe scheme filtering (Issue #1283).
"""
import os
import sys
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.docx_link_extractor import extract_docx_links


def test_extract_docx_links_filters_unsafe(tmp_path):
    docx_file = tmp_path / "resume.docx"
    rels_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
      <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" Target="https://github.com/student" TargetMode="External"/>
      <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" Target="javascript:alert(1)" TargetMode="External"/>
    </Relationships>"""
    doc_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
                xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
      <w:body>
        <w:p>
          <w:hyperlink r:id="rId1"><w:r><w:t>GitHub</w:t></w:r></w:hyperlink>
          <w:hyperlink r:id="rId2"><w:r><w:t>Click Me</w:t></w:r></w:hyperlink>
        </w:p>
      </w:body>
    </w:document>"""

    with zipfile.ZipFile(docx_file, "w") as zf:
        zf.writestr("word/_rels/document.xml.rels", rels_xml)
        zf.writestr("word/document.xml", doc_xml)

    res = extract_docx_links(str(docx_file))
    assert res["success"] is True
    assert res["total_links"] == 1
    assert res["ignored_unsafe_count"] == 1
    assert res["links"][0]["label"] == "GitHub"
    assert res["links"][0]["url"] == "https://github.com/student"
