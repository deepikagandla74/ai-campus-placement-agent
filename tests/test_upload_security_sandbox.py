import io
from pathlib import Path
import time
import unittest
import zipfile

from utils.upload_security_sandbox import (
    UploadSecurityError,
    extract_docx_text_safe,
    inspect_docx_security,
    inspect_pdf_security,
    process_in_temp_dir,
    run_with_timeout,
)


def _make_pdf_bytes(num_pages: int = 1, extra_tokens: bytes = b"") -> bytes:
    pages = "\n".join(
        f"{i + 3} 0 obj\n<< /Type /Page /Parent 2 0 R >>\nendobj"
        for i in range(num_pages)
    ).encode("latin-1")
    return (
        b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
        + f"2 0 obj\n<< /Type /Pages /Count {num_pages} >>\nendobj\n".encode("latin-1")
        + pages
        + b"\n"
        + extra_tokens
        + b"\n%%EOF\n"
    )


def _make_docx_bytes(
    body_text: str = "Software Engineer Resume Python Flask SQL",
    extra_entries: dict[str, bytes] | None = None,
) -> bytes:
    buf = io.BytesIO()
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body><w:p><w:r><w:t>{body_text}</w:t></w:r></w:p></w:body></w:document>"
    )
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", doc_xml)
        for name, content in (extra_entries or {}).items():
            zf.writestr(name, content)
    return buf.getvalue()


class UploadSecuritySandboxTests(unittest.TestCase):
    def test_pdf_huge_page_count_and_embedded_scripts_rejected(self):
        huge_pdf = _make_pdf_bytes(num_pages=25)
        with self.assertRaises(UploadSecurityError) as ctx:
            inspect_pdf_security(huge_pdf, max_pages=20)
        self.assertIn("25 pages", str(ctx.exception))

        js_pdf = _make_pdf_bytes(num_pages=1, extra_tokens=b"9 0 obj << /S /JavaScript /JS (app.alert(1)) >> endobj")
        with self.assertRaises(UploadSecurityError) as ctx_js:
            inspect_pdf_security(js_pdf)
        self.assertIn("embedded JavaScript", str(ctx_js.exception))

        attach_pdf = _make_pdf_bytes(num_pages=1, extra_tokens=b"9 0 obj << /Names << /EmbeddedFiles 10 0 R >> >> endobj")
        with self.assertRaises(UploadSecurityError) as ctx_att:
            inspect_pdf_security(attach_pdf)
        self.assertIn("embedded attachments", str(ctx_att.exception))

    def test_docx_decompression_bomb_macros_and_external_links_rejected(self):
        # Highly compressible payload triggers compression ratio / expanded size bomb guard
        bomb_docx = _make_docx_bytes(body_text="A" * 200000)
        with self.assertRaises(UploadSecurityError) as ctx_bomb:
            inspect_docx_security(bomb_docx, max_compression_ratio=20.0)
        self.assertIn("decompression bomb", str(ctx_bomb.exception).lower())

        # Macros (vbaProject.bin)
        macro_docx = _make_docx_bytes(extra_entries={"word/vbaProject.bin": b"fake-vba-bytes"})
        with self.assertRaises(UploadSecurityError) as ctx_macro:
            inspect_docx_security(macro_docx)
        self.assertIn("macros", str(ctx_macro.exception).lower())

        # Dangerous external template relationship
        ext_rels = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/attachedTemplate" '
            'Target="https://evil.example/template.dotm" TargetMode="External"/>'
            "</Relationships>"
        ).encode("utf-8")
        ext_docx = _make_docx_bytes(extra_entries={"word/_rels/settings.xml.rels": ext_rels})
        with self.assertRaises(UploadSecurityError) as ctx_ext:
            inspect_docx_security(ext_docx)
        self.assertIn("external", str(ctx_ext.exception).lower())

    def test_normal_resumes_including_github_hyperlinks_are_unaffected(self):
        normal_pdf = _make_pdf_bytes(num_pages=1)
        res_pdf = inspect_pdf_security(normal_pdf)
        self.assertEqual(res_pdf["estimated_pages"], 1)

        hyperlink_rels = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" '
            'Target="https://github.com/student" TargetMode="External"/>'
            "</Relationships>"
        ).encode("utf-8")
        normal_docx = _make_docx_bytes(
            body_text="Alex Student Built Python Flask APIs",
            extra_entries={"word/_rels/document.xml.rels": hyperlink_rels},
        )
        extracted = extract_docx_text_safe(normal_docx)
        self.assertIn("Alex Student", extracted)

    def test_timeout_max_chars_and_temp_dir_cleanup(self):
        with self.assertRaises(UploadSecurityError) as ctx_to:
            run_with_timeout(lambda: time.sleep(0.3), 0.05)
        self.assertIn("timed out", str(ctx_to.exception).lower())

        long_docx = _make_docx_bytes(body_text="Word " * 30)
        with self.assertRaises(UploadSecurityError) as ctx_chars:
            extract_docx_text_safe(long_docx, max_chars=50)
        self.assertIn("maximum allowed", str(ctx_chars.exception).lower())

        seen_paths: list[Path] = []

        def _proc(path: Path) -> str:
            seen_paths.append(path)
            self.assertTrue(path.is_file())
            return path.read_text(encoding="utf-8")

        out = process_in_temp_dir(b"hello", "resume.txt", _proc)
        self.assertEqual(out, "hello")
        self.assertFalse(seen_paths[0].exists())
        self.assertFalse(seen_paths[0].parent.exists())

        # Cleanup also happens when processor raises
        seen_err_paths: list[Path] = []

        def _failing_proc(path: Path) -> None:
            seen_err_paths.append(path)
            raise RuntimeError("parse boom")

        with self.assertRaises(RuntimeError):
            process_in_temp_dir(b"hello", "resume.txt", _failing_proc)
        self.assertFalse(seen_err_paths[0].parent.exists())


if __name__ == "__main__":
    unittest.main()
