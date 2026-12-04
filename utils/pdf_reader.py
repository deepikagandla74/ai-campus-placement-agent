"""
Document reader utilities for PDF and DOCX resume parsing and validation.

Supports extracting clean, structured textual representations from uploaded .pdf
and .docx documents, checking page/paragraph constraints, handling corrupt or
encrypted files gracefully, and validating word/character thresholds.
"""

import io
import logging
import os
import re
import time
from typing import List, Optional, Tuple, Union, Dict, Any
from PyPDF2 import PdfReader
from PyPDF2.errors import PdfReadError
import config
from utils.format_checker import (
    check_pdf_format_compatibility,
    check_resume_format_compatibility,
    get_or_compute_format_compatibility,
)
from utils.text_cleaner import (
    normalize_resume_text,
    get_last_raw_resume_text,
    get_raw_resume_text,
    clear_raw_text_cache,
)
from utils.resume_section_parser import (
    ResumeParseValidationError,
    validate_pasted_resume_text,
)

try:
    import docx
    from docx.opc.exceptions import PackageNotFoundError
except ImportError:  # pragma: no cover
    docx = None
    PackageNotFoundError = Exception

logger = logging.getLogger(__name__)

# Constants for document processing limits
MAX_PDF_PAGES = 10
MAX_DOCX_PARAGRAPHS = 1000
MAX_RESUME_TEXT_CHARS = 25000
MIN_RESUME_TEXT_CHARS = 50
MIN_RESUME_WORD_COUNT = 10
MIN_PDF_EXTRACTED_CHARS = 100
ALLOWED_RESUME_EXTENSIONS = {".pdf", ".docx"}

# File size and signature constants (Issue #153)
MAX_UPLOAD_SIZE_MB = getattr(config, "MAX_UPLOAD_SIZE_MB", 5)
MAX_RESUME_FILE_SIZE_BYTES = getattr(
    config, "MAX_RESUME_FILE_SIZE_BYTES", MAX_UPLOAD_SIZE_MB * 1024 * 1024
)
PDF_MAGIC_BYTES = b"%PDF-"
DOCX_MAGIC_BYTES = b"PK\x03\x04"

class ResumeExtractionError(Exception):
    """Raised when an uploaded resume file cannot be validated or parsed."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def extract_text_from_pdf_bytes(file_bytes: bytes) -> str:
    from utils.upload_security_sandbox import (
        DEFAULT_EXTRACTION_TIMEOUT_SECONDS,
        DEFAULT_MAX_EXTRACTED_CHARS,
        DEFAULT_MAX_PAGES,
        UploadSecurityError,
        inspect_pdf_security,
        process_in_temp_dir,
        run_with_timeout,
    )

    try:
        inspect_pdf_security(file_bytes, max_pages=DEFAULT_MAX_PAGES)
    except UploadSecurityError as sec_err:
        raise ResumeExtractionError(str(sec_err), status_code=400) from sec_err

    def _parse_pdf_in_sandbox(temp_path):
        with open(temp_path, "rb") as fh:
            reader = PdfReader(fh)
            if reader.is_encrypted:
                raise ResumeExtractionError(
                    "This PDF is password-protected. Please upload an unlocked copy of your resume or save/export the PDF without password protection, then try again."
                )
            if len(reader.pages) > DEFAULT_MAX_PAGES:
                raise ResumeExtractionError(
                    f"The uploaded PDF has {len(reader.pages)} pages, exceeding the maximum allowed {DEFAULT_MAX_PAGES} pages."
                )
            pages_text = []
            for page in reader.pages:
                try:
                    page_txt = page.extract_text() or ""
                except Exception:
                    page_txt = ""
                if page_txt.strip():
                    pages_text.append(page_txt)
            return "\n".join(pages_text).strip()

    try:
        extracted = run_with_timeout(
            process_in_temp_dir,
            DEFAULT_EXTRACTION_TIMEOUT_SECONDS,
            file_bytes,
            "resume.pdf",
            _parse_pdf_in_sandbox,
        )
    except UploadSecurityError as sec_err:
        raise ResumeExtractionError(str(sec_err), status_code=400) from sec_err
    except PdfReadError as exc:
        raise ResumeExtractionError(
            "The uploaded PDF is corrupted or unreadable. Please check the file and try again."
        ) from exc

    if len(extracted) > DEFAULT_MAX_EXTRACTED_CHARS:
        raise ResumeExtractionError(
            f"Extracted resume text exceeds the maximum allowed {DEFAULT_MAX_EXTRACTED_CHARS:,} characters."
        )

    min_chars = int(getattr(Config, "MIN_PDF_TEXT_CHARS", 100))
    if len(extracted) < min_chars:
        raise ResumeExtractionError(
            "The uploaded PDF appears to be scanned or image-based with no readable text. "
            "Scanned images are not supported. Please upload a text-based PDF resume or paste your resume text directly."
        )
    return extracted


def extract_text_from_docx_bytes(file_bytes: bytes) -> str:
    from utils.upload_security_sandbox import (
        DEFAULT_EXTRACTION_TIMEOUT_SECONDS,
        DEFAULT_MAX_EXTRACTED_CHARS,
        UploadSecurityError,
        inspect_docx_security,
        process_in_temp_dir,
        run_with_timeout,
    )

    try:
        inspect_docx_security(file_bytes)
    except UploadSecurityError as sec_err:
        raise ResumeExtractionError(str(sec_err), status_code=400) from sec_err

    def _parse_docx_in_sandbox(temp_path):
        with zipfile.ZipFile(temp_path) as archive:
            if "word/document.xml" not in archive.namelist():
                raise ResumeExtractionError("Corrupted DOCX archive: missing document.xml.")
            xml_bytes = archive.read("word/document.xml")

        root = ET.fromstring(xml_bytes)
        paragraphs = []
        for para in root.iter():
            if para.tag.endswith("}p"):
                runs = [node.text for node in para.iter() if node.tag.endswith("}t") and node.text]
                if runs:
                    paragraphs.append("".join(runs))
        return "\n".join(paragraphs).strip()

    try:
        extracted = run_with_timeout(
            process_in_temp_dir,
            DEFAULT_EXTRACTION_TIMEOUT_SECONDS,
            file_bytes,
            "resume.docx",
            _parse_docx_in_sandbox,
        )
    except UploadSecurityError as sec_err:
        raise ResumeExtractionError(str(sec_err), status_code=400) from sec_err
    except zipfile.BadZipFile as exc:
        raise ResumeExtractionError("The uploaded DOCX file is corrupted.") from exc

    if len(extracted) > DEFAULT_MAX_EXTRACTED_CHARS:
        raise ResumeExtractionError(
            f"Extracted resume text exceeds the maximum allowed {DEFAULT_MAX_EXTRACTED_CHARS:,} characters."
        )

    min_chars = int(getattr(Config, "MIN_PDF_TEXT_CHARS", 100))
    if len(extracted) < min_chars:
        raise ResumeExtractionError(
            "Could not extract sufficient text from DOCX document: No extractable text found. "
            "Please upload a text-based resume or paste your resume text directly."
        )
    return extracted


def extract_resume_input(
    uploaded_file=None,
    pasted_text: Optional[str] = None,
) -> str:
    """
    Resolves candidate resume text from either:
      1. An uploaded `.pdf` or `.docx` file, OR
      2. Pasted plain text (validated against MIN/MAX_PASTED_RESUME_CHARS).
    """
    if uploaded_file is not None and getattr(uploaded_file, "filename", ""):
        filename = uploaded_file.filename.strip().lower()
        file_bytes = uploaded_file.read()
        if not file_bytes:
            raise ResumeExtractionError("The uploaded file is empty. Please upload a valid resume.")

        max_bytes = int(getattr(Config, "MAX_UPLOAD_SIZE_MB", 5)) * 1024 * 1024
        if len(file_bytes) > max_bytes:
            raise ResumeExtractionError(
                f"The uploaded file exceeds the maximum allowed size of {getattr(Config, 'MAX_UPLOAD_SIZE_MB', 5)} MB."
            )

        if filename.endswith(".pdf"):
            return extract_text_from_pdf_bytes(file_bytes)
        if filename.endswith(".docx"):
            return extract_text_from_docx_bytes(file_bytes)
        raise ResumeExtractionError(
            "Unsupported file format. Only PDF (.pdf) and Word (.docx) resumes are supported."
        )

    if pasted_text is not None and pasted_text.strip():
        try:
            return validate_pasted_resume_text(pasted_text)
        except ResumeParseValidationError as exc:
            raise ResumeExtractionError(exc.message, status_code=exc.status_code) from exc

    raise ResumeExtractionError(
        "Please upload a supported resume file (.pdf or .docx) or paste your resume text."
    )
def validate_pdf_content(file_input: Union[str, bytes, io.BytesIO, Any]) -> Tuple[bool, str]:
    """
    Verifies that the provided input is genuine PDF content by inspecting the magic byte signature.
    Per PDF specifications, the '%PDF-' header must appear within the first 1024 bytes.
    Returns (is_valid, error_message).
    """
    header = b""
    try:
        if isinstance(file_input, (str, os.PathLike)):
            if not os.path.exists(file_input):
                return False, f"Resume file was not found at path: {file_input}"
            with open(file_input, "rb") as f:
                header = f.read(1024)
        elif isinstance(file_input, (bytes, bytearray)):
            header = bytes(file_input[:1024])
        elif hasattr(file_input, "read") and hasattr(file_input, "seek"):
            pos = file_input.tell()
            header = file_input.read(1024)
            file_input.seek(pos)
        else:
            return False, "Unsupported file input type for PDF content verification."

        if PDF_MAGIC_BYTES in header:
            return True, ""
        return False, "The uploaded file is not a valid PDF document. Please upload a genuine PDF resume (.pdf)."
    except Exception as exc:
        logger.error(f"Error checking PDF magic bytes: {exc}")
        return False, f"Failed to verify PDF document signature: {str(exc)}"


def validate_docx_content(file_input: Union[str, bytes, io.BytesIO, Any]) -> Tuple[bool, str]:
    """
    Verifies that the provided input is a genuine Word (.docx) document (ZIP archive format).
    Returns (is_valid, error_message).
    """
    header = b""
    try:
        if isinstance(file_input, (str, os.PathLike)):
            if not os.path.exists(file_input):
                return False, f"Resume file was not found at path: {file_input}"
            with open(file_input, "rb") as f:
                header = f.read(4)
        elif isinstance(file_input, (bytes, bytearray)):
            header = bytes(file_input[:4])
        elif hasattr(file_input, "read") and hasattr(file_input, "seek"):
            pos = file_input.tell()
            header = file_input.read(4)
            file_input.seek(pos)
        else:
            return False, "Unsupported file input type for DOCX verification."

        if header.startswith(DOCX_MAGIC_BYTES):
            return True, ""
        return False, "The uploaded file is not a valid Word document (.docx). Please upload a genuine .docx resume."
    except Exception as exc:
        logger.error(f"Error checking DOCX magic bytes: {exc}")
        return False, f"Failed to verify DOCX document signature: {str(exc)}"


def validate_file_size(
    file_input: Union[str, bytes, io.BytesIO, Any],
    max_bytes: Optional[int] = None
) -> Tuple[bool, str]:
    """
    Validates whether the resume file size is non-empty and does not exceed the allowed maximum limit.
    Returns (is_valid, error_message).
    """
    effective_max_bytes = max_bytes if max_bytes is not None else getattr(
        config, "MAX_RESUME_FILE_SIZE_BYTES", getattr(config, "MAX_UPLOAD_SIZE_MB", 5) * 1024 * 1024
    )
    max_mb = getattr(config, "MAX_UPLOAD_SIZE_MB", effective_max_bytes // (1024 * 1024))

    size = 0
    try:
        if isinstance(file_input, (str, os.PathLike)):
            if not os.path.exists(file_input):
                return False, f"Resume file was not found at path: {file_input}"
            size = os.path.getsize(file_input)
        elif isinstance(file_input, (bytes, bytearray)):
            size = len(file_input)
        elif hasattr(file_input, "seek") and hasattr(file_input, "tell"):
            pos = file_input.tell()
            file_input.seek(0, os.SEEK_END)
            size = file_input.tell()
            file_input.seek(pos)
        else:
            return False, "Unsupported file input type for size calculation."

        if size == 0:
            return False, "The uploaded file is empty. Please upload a valid resume."

        if size > effective_max_bytes:
            return False, f"The uploaded file exceeds the maximum allowed size of {max_mb} MB. Please upload a smaller file."

        return True, ""
    except Exception as exc:
        logger.error(f"Error checking resume file size: {exc}")
        return False, f"Failed to check resume file size: {str(exc)}"


def validate_resume_file(
    file_input: Union[str, bytes, io.BytesIO, Any],
    filename: str = "",
    max_bytes: Optional[int] = None
) -> Tuple[bool, str]:
    """
    Performs comprehensive pre-parsing validation on an uploaded resume:
    1. Validates file extension against ALLOWED_RESUME_EXTENSIONS (.pdf, .docx).
    2. Validates file size against configured maximum threshold.
    3. Verifies true file content type using magic bytes (e.g. %PDF- for PDF).

    Returns (is_valid, error_message).
    """
    name_to_check = filename or (file_input if isinstance(file_input, str) else "")
    if name_to_check:
        ext = os.path.splitext(name_to_check)[1].lower()
        if ext not in ALLOWED_RESUME_EXTENSIONS:
            ext_display = f"'{ext}'" if ext else "none"
            return False, f"Unsupported file format (Invalid file format {ext_display}). Only PDF (.pdf) and Word (.docx) resumes are supported."
    else:
        ext = ""

    # Size validation
    is_valid_size, size_err = validate_file_size(file_input, max_bytes=max_bytes)
    if not is_valid_size:
        return False, size_err

    # Magic byte signature check
    if ext == ".pdf":
        is_valid_pdf, pdf_err = validate_pdf_content(file_input)
        if not is_valid_pdf:
            return False, pdf_err
    elif ext == ".docx":
        is_valid_docx, docx_err = validate_docx_content(file_input)
        if not is_valid_docx:
            return False, docx_err
    else:
        is_pdf, _ = validate_pdf_content(file_input)
        is_docx, _ = validate_docx_content(file_input)
        if not (is_pdf or is_docx):
            return False, "The uploaded file is not a valid PDF or Word document. Please upload a genuine resume."

    return True, ""


class ScannedPDFError(ValueError):
    """
    Raised when an uploaded PDF has no extractable text or is image-only/scanned.
    Inherits from ValueError for seamless backward compatibility.
    """
    def __init__(
        self,
        message: Optional[str] = None,
        extracted_length: int = 0,
        min_required: int = 100,
    ):
        if message:
            user_message = message
        elif extracted_length == 0:
            user_message = (
                "The uploaded PDF appears to be scanned or image-based with no readable text. "
                "Scanned images are not supported. "
                "PyPDF2 could not extract text from this document. "
                "Please upload a text-based PDF resume or paste your resume text directly."
            )
        else:
            user_message = (
                f"The uploaded PDF appears to be scanned or image-based (found only {extracted_length} "
                f"readable characters, minimum {min_required} required). "
                "Scanned images are not supported. "
                "Please upload a text-based PDF resume or paste your resume text directly."
            )
        super().__init__(user_message)
        self.message = user_message
        self.extracted_length = extracted_length
        self.min_required = min_required


# Alias for unified scanned resume handling across document types
ScannedResumeError = ScannedPDFError


class PasswordProtectedPDFError(ValueError):
    """Raised when a PDF requires a password before its text can be read."""

    def __init__(self) -> None:
        super().__init__(
            "This PDF is password-protected. Please upload an unlocked copy of your resume "
            "or save/export the PDF without password protection, then try again."
        )



def validate_resume_text(text: str) -> Tuple[bool, str]:
    """
    Validates whether resume text satisfies length, word count, and content criteria.
    Returns (is_valid, error_message).
    """
    if not text or not text.strip():
        return False, "Resume content cannot be empty. Please provide your resume details."

    cleaned = text.strip()
    if len(cleaned) < MIN_RESUME_TEXT_CHARS:
        return False, f"Resume content is too short (minimum {MIN_RESUME_TEXT_CHARS} characters required for analysis)."

    words = [w for w in cleaned.split() if w.strip()]
    if len(words) < MIN_RESUME_WORD_COUNT:
        return False, f"Resume content must contain at least {MIN_RESUME_WORD_COUNT} words (education, skills, or experience)."

    return True, ""


def extract_text_from_pdf(pdf_path: str) -> str:
    """
    Extracts and returns text content from a PDF file using PyPDF2.
    Enforces file size limits, verifies genuine PDF content signature, enforces maximum page limits,
    verifies encryption status, and validates extracted text.
    Enforces maximum page limits, verifies encryption status, detects scanned or image-based PDFs,
    and validates extracted text.
    """
    if not os.path.exists(pdf_path):
        logger.error(f"File not found: {pdf_path}")
        raise FileNotFoundError(f"Resume file was not found at path: {pdf_path}")

    # Enforce file size limit before parsing
    is_valid_size, size_err = validate_file_size(pdf_path)
    if not is_valid_size:
        logger.warning(f"PDF size validation failed for {pdf_path}: {size_err}")
        raise ValueError(size_err)

    # Enforce genuine PDF content signature (magic bytes) before parsing
    is_valid_type, type_err = validate_pdf_content(pdf_path)
    if not is_valid_type:
        logger.warning(f"PDF content validation failed for {pdf_path}: {type_err}")
        raise ValueError(type_err)

    text_content = ""
    min_chars = getattr(config, "MIN_PDF_TEXT_CHARS", getattr(config, "MIN_PDF_EXTRACTED_CHARS", MIN_PDF_EXTRACTED_CHARS))
    try:
        logger.info(f"Initiating text extraction from PDF: {pdf_path}")
        reader = PdfReader(pdf_path)

        if getattr(reader, "is_encrypted", False):
            raise PasswordProtectedPDFError()

        num_pages = len(reader.pages)
        if num_pages == 0:
            raise ScannedPDFError(
                message=(
                    "The PDF file contains no readable pages. "
                    "Scanned images and empty documents are not supported. "
                    "Please upload a text-based PDF resume or paste your resume text directly."
                ),
                extracted_length=0,
                min_required=min_chars
            )

        if num_pages > MAX_PDF_PAGES:
            raise ValueError(
                f"The uploaded PDF contains {num_pages} pages, exceeding the {MAX_PDF_PAGES}-page limit for resumes. "
                "Please upload a standard concise campus placement resume."
            )

        pages_text: List[str] = []
        for page_idx, page in enumerate(reader.pages):
            page_text = page.extract_text()
            if page_text:
                pages_text.append(page_text)
                text_content += page_text + "\n"

        # Apply artifact normalization (ligatures, hyphenated wraps, bullets, headers) (#645)
        cleaned_text = normalize_resume_text(
            text_content,
            pages_text=pages_text if len(pages_text) > 1 else None,
            store_raw=True,
            text_id=pdf_path,
        )

        # Detect empty or scanned/image-only PDFs (< min_chars characters)
        if len(cleaned_text) < min_chars:
            logger.warning(
                f"Extracted PDF text density is low ({len(cleaned_text)} characters extracted, "
                f"minimum {min_chars} required). PDF appears to be scanned or image-based."
            )

            # Check if local OCR fallback is explicitly enabled in configuration
            if getattr(config, "ENABLE_OCR_FALLBACK", False):
                logger.info("Attempting local OCR fallback as ENABLE_OCR_FALLBACK is enabled...")
                try:
                    ocr_candidate = extract_text_with_ocr_fallback(pdf_path)
                    if len(ocr_candidate.strip()) >= min_chars:
                        cleaned_text = ocr_candidate.strip()
                        logger.info(f"Local OCR fallback succeeded ({len(cleaned_text)} characters extracted).")
                    else:
                        logger.warning("Local OCR fallback yielded insufficient text.")
                except Exception as ocr_err:
                    logger.warning(f"Local OCR fallback encountered error: {ocr_err}")

        # If still below threshold after optional OCR fallback, halt analysis with ScannedPDFError
        if len(cleaned_text) < min_chars:
            logger.warning(
                f"Halting analysis: PDF '{pdf_path}' appears to be scanned or image-based "
                f"({len(cleaned_text)} chars extracted, minimum {min_chars} required)."
            )
            raise ScannedPDFError(extracted_length=len(cleaned_text), min_required=min_chars)

        is_valid, validation_msg = validate_resume_text(cleaned_text)
        if not is_valid:
            logger.warning(f"Extracted PDF text validation failed: {validation_msg}")
            raise ValueError(
                f"Could not extract sufficient text from PDF: {validation_msg} "
                "Please upload a readable text-based PDF resume or paste your resume text directly."
            )

        # Enforce maximum character boundary to avoid excessive token consumption
        if len(cleaned_text) > MAX_RESUME_TEXT_CHARS:
            logger.warning(
                f"PDF text length ({len(cleaned_text)} chars) exceeded limit. Truncating to {MAX_RESUME_TEXT_CHARS} chars."
            )
            cleaned_text = cleaned_text[:MAX_RESUME_TEXT_CHARS]

        logger.info(f"PDF text extraction completed successfully ({len(cleaned_text)} characters).")
        return cleaned_text

    except FileNotFoundError:
        logger.error(f"File not found: {pdf_path}")
        raise FileNotFoundError(f"Resume file was not found at path: {pdf_path}")
    except PasswordProtectedPDFError:
        logger.warning("Rejected password-protected PDF upload.")
        raise
    except (ScannedPDFError, ValueError) as ve:
        logger.error("Validation error reading PDF: %s", str(ve))
        raise ve
    except PdfReadError as pre:
        if any(term in str(pre).lower() for term in ("decrypt", "password", "encrypted")):
            logger.warning("Rejected password-protected PDF after parser decryption failure.")
            raise PasswordProtectedPDFError() from pre
        logger.error(f"PyPDF2 ReadError encountered: {str(pre)}")
        raise ValueError("The uploaded PDF is corrupted or unreadable. Please check the file and try again.")
    except Exception as e:
        logger.error(f"Unexpected error reading PDF: {str(e)}")
        raise ValueError(f"Unable to read PDF file: {str(e)}")


def extract_text_with_ocr_fallback(pdf_path: str) -> str:
    """
    Optional optical character recognition (OCR) fallback using pytesseract.
    Only triggered when ENABLE_OCR_FALLBACK is enabled in config.
    Does not trigger any LLM/AI API calls.
    """
    if not getattr(config, "ENABLE_OCR_FALLBACK", False):
        logger.info("OCR fallback is disabled (ENABLE_OCR_FALLBACK=False).")
        return ""

    logger.info(f"Triggering local OCR fallback for PDF: {pdf_path}")
    try:
        import pytesseract
        from pdf2image import convert_from_path

        logger.info(f"Attempting pytesseract OCR extraction for {pdf_path}")
        images = convert_from_path(pdf_path, first_page=1, last_page=MAX_PDF_PAGES)
        tesseract_lines = []
        for img in images:
            page_str = pytesseract.image_to_string(img)
            if page_str.strip():
                tesseract_lines.append(page_str.strip())

        combined_tess = "\n".join(tesseract_lines).strip()
        if combined_tess:
            logger.info(f"pytesseract OCR extraction succeeded ({len(combined_tess)} chars).")
            return combined_tess
    except ImportError:
        logger.warning("pytesseract or pdf2image is not installed. Skipping local OCR fallback.")
    except Exception as tess_err:
        logger.warning(f"pytesseract OCR attempt failed: {tess_err}")

    return ""


def extract_text_from_docx(docx_source: Union[str, io.BytesIO, bytes, bytearray]) -> str:
    """
    Extracts structured text content from a Microsoft Word (.docx) document.

    Iterates through body paragraphs, tables (rows and cells), and section headers/footers
    where applicable to assemble a complete textual resume profile.

    Parameters:
        docx_source: File path (str), binary stream (io.BytesIO), or raw bytes pointing to the .docx file.

    Returns:
        Cleaned, extracted text string from the DOCX document.

    Raises:
        ImportError: If python-docx library is not installed in the environment.
        FileNotFoundError: If the specified file path does not exist on disk.
        ValueError: If file is malformed, password-locked, empty, or fails validation checks.
        RuntimeError: For other unexpected document processing errors.
    """
    if docx is None:
        logger.error("python-docx package is not available for DOCX parsing.")
        raise ImportError(
            "DOCX parsing support requires the 'python-docx' library. Please install python-docx."
        )

    if isinstance(docx_source, (bytes, bytearray)):
        docx_source = io.BytesIO(docx_source)

    logger.info(f"Initiating text extraction from DOCX source: {docx_source}")
    if isinstance(docx_source, str) and not os.path.exists(docx_source):
        logger.error(f"DOCX file not found: {docx_source}")
        raise FileNotFoundError(f"Resume file was not found at path: {docx_source}")

    try:
        doc = docx.Document(docx_source)
    except FileNotFoundError:
        logger.error(f"DOCX file not found: {docx_source}")
        raise FileNotFoundError(f"Resume file was not found at path: {docx_source}")
    except PackageNotFoundError as pnfe:
        logger.error(f"DOCX package corrupted or not a valid zip archive: {pnfe}")
        raise ValueError(
            "The uploaded file is not a valid or readable Word document (.docx). "
            "Please ensure it is not corrupt or saved in legacy binary .doc format."
        )
    except Exception as exc:
        logger.error(f"Unexpected error opening DOCX document: {exc}")
        raise ValueError(f"Unable to read Word document (.docx): {str(exc)}")

    extracted_lines: List[str] = []

    try:
        # Extract paragraph text
        paragraph_count = len(doc.paragraphs)
        if paragraph_count > MAX_DOCX_PARAGRAPHS:
            logger.warning(
                f"DOCX contains {paragraph_count} paragraphs, which is unusually long for a resume."
            )

        for paragraph in doc.paragraphs:
            text = paragraph.text.strip()
            if text:
                extracted_lines.append(text)

        # Extract text from tables (common in resume templates for education/skills)
        for table in doc.tables:
            for row in table.rows:
                row_cells_text = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                if row_cells_text:
                    # Deduplicate adjacent merged cells having identical text
                    deduped_cells = []
                    for c_text in row_cells_text:
                        if not deduped_cells or deduped_cells[-1] != c_text:
                            deduped_cells.append(c_text)
                    if deduped_cells:
                        extracted_lines.append(" | ".join(deduped_cells))

        # Extract header and footer text if present
        for section in doc.sections:
            try:
                for header_para in section.header.paragraphs:
                    h_text = header_para.text.strip()
                    if h_text and h_text not in extracted_lines:
                        extracted_lines.insert(0, h_text)
            except Exception as hdr_err:
                logger.debug(f"Could not read section header: {hdr_err}")

        raw_combined_text = "\n".join(extracted_lines).strip()
        combined_text = normalize_resume_text(
            raw_combined_text,
            store_raw=True,
            text_id=str(docx_source),
        )

        # Validate extracted text content
        if not combined_text:
            logger.warning(
                "Halting analysis: DOCX document contains no extractable text. Document appears to contain scanned images or empty blocks."
            )
            raise ValueError(
                "Could not extract sufficient text from DOCX document: No extractable text found. "
                "Scanned images and image-only documents are not supported. "
                "Please upload a text-based resume (PDF or DOCX) with selectable text, or paste your resume text directly."
            )

        is_valid, validation_msg = validate_resume_text(combined_text)
        if not is_valid:
            logger.warning(f"Extracted DOCX text validation failed: {validation_msg}")
            raise ValueError(
                f"Could not extract sufficient text from DOCX document: {validation_msg} "
                "Scanned images and image-only documents are not supported. "
                "Ensure your Word document contains actual text rather than embedded images or empty sections."
            )

        # Enforce maximum character boundary
        if len(combined_text) > MAX_RESUME_TEXT_CHARS:
            logger.warning(
                f"DOCX text length ({len(combined_text)} chars) exceeded limit. Truncating to {MAX_RESUME_TEXT_CHARS} chars."
            )
            combined_text = combined_text[:MAX_RESUME_TEXT_CHARS]

        logger.info(
            f"DOCX text extraction completed successfully ({len(combined_text)} characters, "
            f"{len(extracted_lines)} content blocks)."
        )
        return combined_text

    except ValueError as ve:
        raise ve
    except Exception as e:
        logger.error(f"Error parsing DOCX content: {str(e)}")
        raise RuntimeError(f"Failed to parse Word document: {str(e)}")


def deinterleave_two_column_text(text: str) -> str:
    """
    Detects if text contains a side-by-side two-column layout separated by '|'
    and un-interleaves it into sequential column text blocks.
    """
    if not text:
        return ""
    lines = text.splitlines()
    pipe_indices = []
    for line in lines:
        if line.count("|") == 1:
            idx = line.find("|")
            if idx > 15:
                pipe_indices.append(idx)

    if len(pipe_indices) < 3:
        return text

    from collections import Counter
    c = Counter(pipe_indices)
    modal_idx, count = c.most_common(1)[0]

    # Only treat as 2-column layout if at least 3 lines share a vertically aligned column divider
    if count >= 3:
        top_lines: List[str] = []
        left_col: List[str] = []
        right_col: List[str] = []
        in_columns = False

        for line in lines:
            split_pos = None
            for p in range(modal_idx - 4, modal_idx + 5):
                if p < len(line) and line[p] == '|':
                    split_pos = p
                    break
            if split_pos is not None:
                in_columns = True
                l_part = line[:split_pos].strip()
                r_part = line[split_pos + 1:].strip()
                if l_part:
                    left_col.append(l_part)
                if r_part:
                    right_col.append(r_part)
            elif not in_columns:
                top_lines.append(line)
            else:
                left_col.append(line)

        return "\n".join(top_lines) + "\n\n" + "\n".join(left_col) + "\n\n" + "\n".join(right_col)

    return text


def standardize_resume_sections(text: str) -> Dict[str, str]:
    """
    Parses unstructured or semi-structured resume text into standardized canonical sections:
    - Education
    - Technical Skills
    - Work Experience / Internships
    - Projects
    - Certifications & Achievements
    - Summary & Profile

    Returns a dictionary of {section_name: section_content}.
    """
    if not text or not text.strip():
        return {}

    raw_text = deinterleave_two_column_text(text.strip())

    section_patterns = [
        ("summary", re.compile(r"(?:^|\n)\s*(?:[#*_\-~=]+\s*)?(?:professional summary|executive summary|career objective|about me|summary|objective|profile)(?:\s*[:\n]|\s*$)", re.IGNORECASE)),
        ("education", re.compile(r"(?:^|\n)\s*(?:[#*_\-~=]+\s*)?(?:education|academic background|academics|qualifications|academic credentials|degrees?)(?:\s*[:\n]|\s*$)", re.IGNORECASE)),
        ("skills", re.compile(r"(?:^|\n)\s*(?:[#*_\-~=]+\s*)?(?:technical skills|skills & tools|core competencies|skills|technologies|tech stack|key skills|competencies)(?:\s*[:\n]|\s*$)", re.IGNORECASE)),
        ("experience", re.compile(r"(?:^|\n)\s*(?:[#*_\-~=]+\s*)?(?:work experience|professional experience|experience|employment history|internships|work history|career history)(?:\s*[:\n]|\s*$)", re.IGNORECASE)),
        ("projects", re.compile(r"(?:^|\n)\s*(?:[#*_\-~=]+\s*)?(?:academic projects|key projects|personal projects|portfolio projects|projects)(?:\s*[:\n]|\s*$)", re.IGNORECASE)),
        ("certifications", re.compile(r"(?:^|\n)\s*(?:[#*_\-~=]+\s*)?(?:certifications|certificates|licenses|achievements|awards|honors|publications|extracurricular activities|activities)(?:\s*[:\n]|\s*$)", re.IGNORECASE)),
    ]

    found_matches = []
    for sec_key, pattern in section_patterns:
        for match in pattern.finditer(raw_text):
            found_matches.append({
                "key": sec_key,
                "start": match.start(),
                "end": match.end(),
                "matched_text": match.group().strip()
            })

    found_matches.sort(key=lambda m: m["start"])

    filtered_matches = []
    last_end = 0
    for m in found_matches:
        if m["start"] >= last_end:
            filtered_matches.append(m)
            last_end = m["end"]

    sections: Dict[str, str] = {
        "summary": "",
        "education": "",
        "skills": "",
        "experience": "",
        "projects": "",
        "certifications": "",
    }

    if not filtered_matches:
        sections["summary"] = raw_text
        return {k: v for k, v in sections.items() if v}

    first_start = filtered_matches[0]["start"]
    if first_start > 0:
        intro_content = raw_text[:first_start].strip()
        if intro_content:
            sections["summary"] = intro_content

    for idx, match_info in enumerate(filtered_matches):
        sec_key = match_info["key"]
        content_start = match_info["end"]
        content_end = filtered_matches[idx + 1]["start"] if idx + 1 < len(filtered_matches) else len(raw_text)
        chunk = raw_text[content_start:content_end].strip()

        if chunk:
            if sections.get(sec_key):
                sections[sec_key] += "\n" + chunk
            else:
                sections[sec_key] = chunk

    return {k: v.strip() for k, v in sections.items() if v.strip()}


def format_standardized_resume(sections: Dict[str, str]) -> str:
    """
    Assembles a standardized, cleanly formatted Markdown representation of the resume
    from structured section blocks for downstream agent consumption.
    """
    if not sections:
        return ""

    label_map = [
        ("summary", "Contact & Professional Summary"),
        ("education", "Education & Qualifications"),
        ("skills", "Technical Skills & Competencies"),
        ("experience", "Work Experience & Internships"),
        ("projects", "Key Projects & Portfolio"),
        ("certifications", "Certifications, Awards & Achievements"),
    ]

    parts: List[str] = []
    for key, title in label_map:
        content = sections.get(key, "").strip()
        if content:
            parts.append(f"### {title}\n{content}")

    for key, content in sections.items():
        if key not in dict(label_map) and content.strip():
            clean_title = key.replace("_", " ").title()
            parts.append(f"### {clean_title}\n{content.strip()}")

    return "\n\n".join(parts).strip()


def extract_text_from_file(file_path: str, standardize: bool = True) -> str:
    """
    Unified resume text extractor that routes automatically based on file extension (.pdf or .docx).
    When standardize=True, structures sections into canonical blocks for clean downstream agent consumption.

    Parameters:
        file_path: Filesystem path to the resume file.
        standardize: Whether to standardize and format canonical sections (default True).

    Returns:
        Validated text extracted from the document.

    Raises:
        ValueError: If file extension is unsupported or content fails validation.
        FileNotFoundError: If the file does not exist.
        RuntimeError: For parsing failures.
    """
    # Pre-validate file type, size, and content signature before any parsing occurs
    is_valid_file, file_err = validate_resume_file(file_path, filename=file_path)
    if not is_valid_file:
        raise ValueError(file_err)

    start_extraction_time = time.perf_counter()
    try:
        lower_path = file_path.lower()
        if lower_path.endswith(".pdf"):
            raw_text = extract_text_from_pdf(file_path)
        elif lower_path.endswith(".docx"):
            raw_text = extract_text_from_docx(file_path)
        else:
            raise ValueError(
                "Unsupported file format. Only PDF (.pdf) and Word documents (.docx) are supported."
            )

        if standardize:
            sections = standardize_resume_sections(raw_text)
            standardized_text = format_standardized_resume(sections)
            if standardized_text:
                return standardized_text
        return raw_text
    finally:
        extraction_dur_ms = (time.perf_counter() - start_extraction_time) * 1000.0
        try:
            from utils.performance_monitor import record_file_timing
            record_file_timing(extraction_dur_ms, op_count=1)
        except Exception:
            pass


def check_pdf_format(file_path: str) -> Dict[str, Any]:
    """
    Format check in the PDF reading step (Issue #474).
    Reports: number of pages, estimated multi-column layout, presence of tables,
    embedded images, and text extraction legibility.
    """
    return check_pdf_format_compatibility(file_path)
