import gzip
import hashlib
import threading
from typing import Any, Dict, FrozenSet, Optional, Sequence, Tuple
from flask import Request, Response

DEFAULT_MIN_GZIP_BYTES = 512
DEFAULT_GZIP_LEVEL = 6

COMPRESSIBLE_MIME_PREFIXES: Tuple[str, ...] = (
    "text/",
    "application/json",
    "application/javascript",
    "application/x-javascript",
    "application/xml",
    "image/svg+xml",
)

NON_COMPRESSIBLE_MIME_PREFIXES: Tuple[str, ...] = (
    "image/png",
    "image/jpeg",
    "image/gif",
    "image/webp",
    "application/zip",
    "application/gzip",
    "application/pdf",
    "application/octet-stream",
)


class ResponseOptimizerError(Exception):
    """Raised when response optimizer configuration inputs fail validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def compute_weak_sha256_etag(payload: bytes) -> str:
    """
    Generates a deterministic SHA-256 weak ETag (`W/"<24-hex>"`) per RFC 9110.
    Weak ETags remain semantically valid across representation-level gzip encoding.
    """
    digest = hashlib.sha256(payload).hexdigest()[:24]
    return f'W/"{digest}"'


def _normalize_etag_token(raw_tag: str) -> str:
    tag = (raw_tag or "").strip()
    if tag.startswith(("W/", "w/")):
        tag = tag[2:].strip()
    return tag


def matches_if_none_match(if_none_match_header: Optional[str], current_etag: str) -> bool:
    """
    Evaluates an HTTP `If-None-Match` header against `current_etag` using weak
    comparison semantics (RFC 9110 Section 13.1.2).
    """
    if not if_none_match_header or not current_etag:
        return False

    header_val = if_none_match_header.strip()
    if header_val == "*":
        return True

    target_norm = _normalize_etag_token(current_etag)
    if not target_norm:
        return False

    for candidate in header_val.split(","):
        if _normalize_etag_token(candidate) == target_norm:
            return True
    return False


def accepts_gzip_encoding(accept_encoding_header: Optional[str]) -> bool:
    """
    Parses `Accept-Encoding` and returns True if `gzip` is accepted with `q > 0`.
    """
    if not accept_encoding_header:
        return False

    for part in accept_encoding_header.split(","):
        tokens = [t.strip().lower() for t in part.split(";") if t.strip()]
        if not tokens:
            continue
        encoding_name = tokens[0]
        if encoding_name not in ("gzip", "*"):
            continue

        q_val = 1.0
        for param in tokens[1:]:
            if param.startswith("q="):
                try:
                    q_val = float(param[2:])
                except ValueError:
                    q_val = 1.0
        if q_val > 0.0:
            return True

    return False


def is_compressible_mimetype(mimetype: Optional[str]) -> bool:
    mime = (mimetype or "").split(";", 1)[0].strip().lower()
    if not mime:
        return False
    if any(mime.startswith(prefix) for prefix in NON_COMPRESSIBLE_MIME_PREFIXES):
        return False
    return any(mime.startswith(prefix) for prefix in COMPRESSIBLE_MIME_PREFIXES)


def _append_vary_header(response: Response, token: str = "Accept-Encoding") -> None:
    existing = response.headers.get("Vary", "")
    if not existing:
        response.headers["Vary"] = token
        return
    parts = [p.strip() for p in existing.split(",") if p.strip()]
    if not any(p.lower() == token.lower() for p in parts):
        parts.append(token)
        response.headers["Vary"] = ", ".join(parts)


class ResponseOptimizer:
    """
    Thread-safe HTTP response optimizer handling:
      1. Deterministic SHA-256 weak ETag generation & `If-None-Match` 304 short-circuiting
      2. Conditional `Accept-Encoding: gzip` compression for eligible bodies > 512 bytes
      3. Rolling bandwidth & 304 hit-rate telemetry
    """

    def __init__(
        self,
        min_gzip_bytes: int = DEFAULT_MIN_GZIP_BYTES,
        gzip_level: int = DEFAULT_GZIP_LEVEL,
        excluded_prefixes: Sequence[str] = ("/api/perf/compression-stats",),
    ) -> None:
        if int(min_gzip_bytes) < 0:
            raise ResponseOptimizerError("min_gzip_bytes must be non-negative.")
        if not (1 <= int(gzip_level) <= 9):
            raise ResponseOptimizerError("gzip_level must be between 1 and 9.")

        self._min_gzip_bytes = int(min_gzip_bytes)
        self._gzip_level = int(gzip_level)
        self._excluded_prefixes: Tuple[str, ...] = tuple(excluded_prefixes)
        self._lock = threading.RLock()

        # Telemetry counters
        self._responses_inspected = 0
        self._etag_304_short_circuits = 0
        self._gzip_compressed_count = 0
        self._raw_bytes_total = 0
        self._transmitted_bytes_total = 0

    @property
    def min_gzip_bytes(self) -> int:
        return self._min_gzip_bytes

    def is_path_excluded(self, path: str) -> bool:
        return any(path.startswith(prefix) for prefix in self._excluded_prefixes)

    def optimize_response(self, request: Request, response: Response) -> Response:
        """
        Applies weak SHA-256 ETag 304 short-circuiting and `gzip` compression
        (> `min_gzip_bytes`) to eligible buffered Flask responses.
        """
        if self.is_path_excluded(request.path or ""):
            return response

        # Never buffer streaming/chunked responses or non-2xx/3xx error bodies
        if response.direct_passthrough or not (200 <= response.status_code < 300):
            return response

        if "Content-Encoding" in response.headers:
            return response

        raw_body = response.get_data()
        raw_len = len(raw_body)

        with self._lock:
            self._responses_inspected += 1
            self._raw_bytes_total += raw_len

        # 1. Compute / preserve weak SHA-256 ETag on GET and HEAD responses
        if request.method in ("GET", "HEAD") and raw_len > 0:
            etag = response.headers.get("ETag")
            if not etag:
                etag = compute_weak_sha256_etag(raw_body)
                response.headers["ETag"] = etag

            _append_vary_header(response, "Accept-Encoding")

            if matches_if_none_match(request.headers.get("If-None-Match"), etag):
                response.set_data(b"")
                response.status_code = 304
                response.headers.pop("Content-Length", None)
                response.headers.pop("Content-Encoding", None)
                with self._lock:
                    self._etag_304_short_circuits += 1
                return response

        # 2. Apply gzip compression strictly above `min_gzip_bytes` (default > 512 bytes)
        if (
            raw_len > self._min_gzip_bytes
            and accepts_gzip_encoding(request.headers.get("Accept-Encoding"))
            and is_compressible_mimetype(response.mimetype)
        ):
            compressed_body = gzip.compress(raw_body, compresslevel=self._gzip_level)
            # Only emit compressed payload if it actually shrinks wire size
            if len(compressed_body) < raw_len:
                response.set_data(compressed_body)
                response.headers["Content-Encoding"] = "gzip"
                response.headers["Content-Length"] = str(len(compressed_body))
                _append_vary_header(response, "Accept-Encoding")
                with self._lock:
                    self._gzip_compressed_count += 1
                    self._transmitted_bytes_total += len(compressed_body)
                return response

        with self._lock:
            self._transmitted_bytes_total += raw_len
        return response

    def reset_stats(self) -> None:
        with self._lock:
            self._responses_inspected = 0
            self._etag_304_short_circuits = 0
            self._gzip_compressed_count = 0
            self._raw_bytes_total = 0
            self._transmitted_bytes_total = 0

    def get_stats(self) -> Dict[str, Any]:
        with self._lock:
            saved_bytes = max(0, self._raw_bytes_total - self._transmitted_bytes_total)
            savings_pct = (
                round((saved_bytes / self._raw_bytes_total) * 100.0, 2)
                if self._raw_bytes_total > 0
                else 0.0
            )
            return {
                "min_gzip_bytes": self._min_gzip_bytes,
                "gzip_level": self._gzip_level,
                "responses_inspected": self._responses_inspected,
                "etag_304_short_circuits": self._etag_304_short_circuits,
                "gzip_compressed_count": self._gzip_compressed_count,
                "raw_bytes_total": self._raw_bytes_total,
                "transmitted_bytes_total": self._transmitted_bytes_total,
                "bytes_saved_total": saved_bytes,
                "bandwidth_savings_pct": savings_pct,
            }


_DEFAULT_RESPONSE_OPTIMIZER = ResponseOptimizer()


def get_default_response_optimizer() -> ResponseOptimizer:
    return _DEFAULT_RESPONSE_OPTIMIZER