import hashlib
import json
import os
import shutil
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple
from flask import Response

IMMUTABLE_CACHE_CONTROL_HEADER = "public, max-age=31536000, immutable"
DEFAULT_CACHE_CONTROL_HEADER = "public, max-age=300"


class StaticAssetManifestError(Exception):
    """Raised when static asset build or manifest operations fail validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def compute_sha256_short(content: bytes, length: int = 12) -> str:
    return hashlib.sha256(content).hexdigest()[: max(8, int(length))]


def minify_js_source(source: str) -> str:
    """
    Zero-dependency state-machine JavaScript minifier that strips single-line (`//`)
    and multi-line (`/* ... */`) comments and collapses redundant whitespace/newlines
    while preserving single-quoted strings, double-quoted strings, backtick template
    literals, and regex literals.
    """
    n = len(source)
    out: List[str] = []
    i = 0

    def _last_non_ws_char() -> str:
        for ch in reversed(out):
            if not ch.isspace():
                return ch
        return ""

    def _can_start_regex(prev_ch: str) -> bool:
        if not prev_ch:
            return True
        return prev_ch in "=(:,[!&|?{};~+-*%^<>/"

    while i < n:
        ch = source[i]
        nxt = source[i + 1] if i + 1 < n else ""

        # 1. Single-line comment `// ...`
        if ch == "/" and nxt == "/":
            i += 2
            while i < n and source[i] not in ("\n", "\r"):
                i += 1
            continue

        # 2. Multi-line block comment `/* ... */`
        if ch == "/" and nxt == "*":
            i += 2
            while i + 1 < n and not (source[i] == "*" and source[i + 1] == "/"):
                i += 1
            i += 2
            if out and not out[-1].isspace():
                out.append(" ")
            continue

        # 3. String or template literal (`'...'`, `"..."`, `` `...` ``)
        if ch in ("'", '"', "`"):
            quote = ch
            out.append(ch)
            i += 1
            while i < n:
                c = source[i]
                out.append(c)
                if c == "\\" and i + 1 < n:
                    out.append(source[i + 1])
                    i += 2
                    continue
                if c == quote:
                    i += 1
                    break
                i += 1
            continue

        # 4. Regex literal `/pattern/flags`
        if ch == "/" and _can_start_regex(_last_non_ws_char()):
            out.append(ch)
            i += 1
            in_char_class = False
            while i < n:
                c = source[i]
                out.append(c)
                if c == "\\" and i + 1 < n:
                    out.append(source[i + 1])
                    i += 2
                    continue
                if c == "[":
                    in_char_class = True
                elif c == "]" and in_char_class:
                    in_char_class = False
                elif c == "/" and not in_char_class:
                    i += 1
                    while i < n and source[i].isalpha():
                        out.append(source[i])
                        i += 1
                    break
                i += 1
            continue

        # 5. Whitespace collapsing
        if ch.isspace():
            has_newline = False
            while i < n and source[i].isspace():
                if source[i] in ("\n", "\r"):
                    has_newline = True
                i += 1

            prev_ch = _last_non_ws_char()
            next_ch = source[i] if i < n else ""
            if not prev_ch or not next_ch:
                continue

            # Keep a single space between identifier/number tokens so `const x` doesn't merge into `constx`
            if (prev_ch.isalnum() or prev_ch in ("_", "$")) and (
                next_ch.isalnum() or next_ch in ("_", "$")
            ):
                out.append(" ")
            elif has_newline and prev_ch in (")", "]", "}", "'", '"', "`") and (
                next_ch.isalnum() or next_ch in ("_", "$")
            ):
                out.append("\n")
            continue

        out.append(ch)
        i += 1

    return "".join(out).strip()


def minify_css_source(source: str) -> str:
    """
    Zero-dependency CSS minifier stripping `/* ... */` block comments and
    collapsing redundant whitespace around structural delimiters while preserving
    quoted strings.
    """
    n = len(source)
    out: List[str] = []
    i = 0

    while i < n:
        ch = source[i]
        nxt = source[i + 1] if i + 1 < n else ""

        if ch == "/" and nxt == "*":
            i += 2
            while i + 1 < n and not (source[i] == "*" and source[i + 1] == "/"):
                i += 1
            i += 2
            continue

        if ch in ("'", '"'):
            quote = ch
            out.append(ch)
            i += 1
            while i < n:
                c = source[i]
                out.append(c)
                if c == "\\" and i + 1 < n:
                    out.append(source[i + 1])
                    i += 2
                    continue
                if c == quote:
                    i += 1
                    break
                i += 1
            continue

        if ch.isspace():
            while i < n and source[i].isspace():
                i += 1
            prev_ch = out[-1] if out else ""
            next_ch = source[i] if i < n else ""
            if prev_ch and next_ch and prev_ch not in "{}:;,>~+" and next_ch not in "{}:;,>~+)":
                out.append(" ")
            continue

        out.append(ch)
        i += 1

    return "".join(out).strip()


def build_static_asset_manifest(
    static_dir: str | Path = Path("static"),
    dist_subdir: str = "dist",
    clean_dist: bool = True,
    include_css: bool = True,
) -> Dict[str, Any]:
    """
    Minifies `static/js/*.js` (and optionally `static/css/*.css`) into
    `static/dist/<stem>.<sha256[:12]>.min.<ext>` and writes `static/dist/manifest.json`.
    """
    base_static = Path(static_dir).resolve()
    if not base_static.exists() or not base_static.is_dir():
        raise StaticAssetManifestError(
            f"Static directory does not exist: '{base_static}'.",
            status_code=404,
        )

    dist_dir = base_static / dist_subdir
    if clean_dist and dist_dir.exists():
        shutil.rmtree(dist_dir)
    dist_dir.mkdir(parents=True, exist_ok=True)

    candidate_files: List[Tuple[str, Path]] = []
    js_dir = base_static / "js"
    if js_dir.exists() and js_dir.is_dir():
        for fp in sorted(js_dir.glob("*.js")):
            if fp.is_file() and not fp.name.endswith(".min.js"):
                candidate_files.append((f"js/{fp.name}", fp))

    if include_css:
        css_dir = base_static / "css"
        if css_dir.exists() and css_dir.is_dir():
            for fp in sorted(css_dir.glob("*.css")):
                if fp.is_file() and not fp.name.endswith(".min.css"):
                    candidate_files.append((f"css/{fp.name}", fp))

    manifest_assets: Dict[str, Dict[str, Any]] = {}
    total_raw_bytes = 0
    total_minified_bytes = 0

    for logical_key, src_path in candidate_files:
        raw_text = src_path.read_text(encoding="utf-8")
        raw_bytes = raw_text.encode("utf-8")

        if src_path.suffix.lower() == ".js":
            minified_text = minify_js_source(raw_text)
            out_ext = "min.js"
        else:
            minified_text = minify_css_source(raw_text)
            out_ext = "min.css"

        minified_bytes = minified_text.encode("utf-8")
        sha256_full = hashlib.sha256(minified_bytes).hexdigest()
        short_hash = sha256_full[:12]

        dist_filename = f"{src_path.stem}.{short_hash}.{out_ext}"
        dist_file_path = dist_dir / dist_filename
        dist_file_path.write_bytes(minified_bytes)

        raw_len = len(raw_bytes)
        min_len = len(minified_bytes)
        saved = max(0, raw_len - min_len)
        reduction_pct = round((saved / raw_len) * 100.0, 2) if raw_len > 0 else 0.0

        total_raw_bytes += raw_len
        total_minified_bytes += min_len

        manifest_assets[logical_key] = {
            "source": logical_key,
            "dist_file": f"{dist_subdir}/{dist_filename}",
            "url": f"/static/{dist_subdir}/{dist_filename}",
            "sha256": sha256_full,
            "short_hash": short_hash,
            "raw_bytes": raw_len,
            "minified_bytes": min_len,
            "reduction_pct": reduction_pct,
            "cache_control": IMMUTABLE_CACHE_CONTROL_HEADER,
        }

    total_saved = max(0, total_raw_bytes - total_minified_bytes)
    overall_reduction_pct = (
        round((total_saved / total_raw_bytes) * 100.0, 2) if total_raw_bytes > 0 else 0.0
    )

    manifest_payload: Dict[str, Any] = {
        "schema_version": "1.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "cache_control": IMMUTABLE_CACHE_CONTROL_HEADER,
        "summary": {
            "assets_built": len(manifest_assets),
            "total_raw_bytes": total_raw_bytes,
            "total_minified_bytes": total_minified_bytes,
            "total_bytes_saved": total_saved,
            "overall_reduction_pct": overall_reduction_pct,
        },
        "assets": manifest_assets,
    }

    manifest_path = dist_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest_payload, indent=2) + "\n", encoding="utf-8")

    return {
        **manifest_payload,
        "manifest_path": str(manifest_path),
    }


class StaticAssetManifestResolver:
    """
    Thread-safe resolver that maps logical static paths (e.g., `js/aptitude_drill.js`)
    to fingerprinted `static/dist/*.min.js` URLs when `manifest.json` exists, falling
    back gracefully to `/static/<logical_path>` when no build manifest is present.
    """

    def __init__(self, manifest_path: str | Path = Path("static/dist/manifest.json")) -> None:
        self._manifest_path = Path(manifest_path)
        self._lock = threading.RLock()
        self._cached_mtime_ns: Optional[int] = None
        self._cached_assets: Dict[str, Dict[str, Any]] = {}

    def _load_if_changed(self) -> Dict[str, Dict[str, Any]]:
        if not self._manifest_path.exists() or not self._manifest_path.is_file():
            with self._lock:
                self._cached_mtime_ns = None
                self._cached_assets = {}
                return {}

        mtime_ns = int(self._manifest_path.stat().st_mtime_ns)
        with self._lock:
            if self._cached_mtime_ns == mtime_ns:
                return self._cached_assets

            raw = json.loads(self._manifest_path.read_text(encoding="utf-8"))
            self._cached_assets = dict(raw.get("assets", {}))
            self._cached_mtime_ns = mtime_ns
            return self._cached_assets

    def resolve_asset_url(self, logical_path: str) -> str:
        clean_key = (logical_path or "").strip().lstrip("/")
        if clean_key.startswith("static/"):
            clean_key = clean_key[len("static/") :]

        assets = self._load_if_changed()
        entry = assets.get(clean_key)
        if entry and entry.get("url"):
            return str(entry["url"])
        return f"/static/{clean_key}"


def apply_immutable_static_cache_headers(
    request_path: str,
    response: Response,
    dist_url_prefix: str = "/static/dist/",
) -> Response:
    """
    Attaches `Cache-Control: public, max-age=31536000, immutable` on fingerprinted
    `static/dist/*` responses (excluding `manifest.json`, which uses a short TTL).
    """
    path = (request_path or "").strip()
    if path.startswith(dist_url_prefix) and not path.endswith("manifest.json"):
        response.headers["Cache-Control"] = IMMUTABLE_CACHE_CONTROL_HEADER
    elif path.startswith("/static/"):
        response.headers.setdefault("Cache-Control", DEFAULT_CACHE_CONTROL_HEADER)
    return response