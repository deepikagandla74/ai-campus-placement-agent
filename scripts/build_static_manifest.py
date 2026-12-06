#!/usr/bin/env python3
"""
Zero-dependency static asset minifier & SHA-256 manifest build CLI.

Strips comments and redundant whitespace from `static/js/*.js` (and `static/css/*.css`)
into `static/dist/<stem>.<sha256[:12]>.min.<ext>`, writes `static/dist/manifest.json`,
and configures `Cache-Control: public, max-age=31536000, immutable` metadata.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Optional, Sequence

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from utils.static_asset_manifest import (  # noqa: E402
    StaticAssetManifestError,
    build_static_asset_manifest,
)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Minify static/js/*.js into static/dist/*.min.js and generate a SHA-256 "
            "static/dist/manifest.json with immutable Cache-Control headers."
        )
    )
    parser.add_argument(
        "--static-dir",
        type=Path,
        default=Path("static"),
        help="Path to the static assets directory (defaults to ./static).",
    )
    parser.add_argument(
        "--dist-subdir",
        default="dist",
        help="Output subdirectory inside --static-dir (defaults to 'dist').",
    )
    parser.add_argument(
        "--no-clean",
        action="store_true",
        default=False,
        help="Do not purge existing files inside static/dist before building.",
    )
    parser.add_argument(
        "--js-only",
        action="store_true",
        default=False,
        help="Only minify JavaScript files (`static/js/*.js`).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        default=False,
        help="Emit machine-readable JSON build manifest output.",
    )

    args = parser.parse_args(argv)
    try:
        manifest = build_static_asset_manifest(
            static_dir=args.static_dir,
            dist_subdir=args.dist_subdir,
            clean_dist=not args.no_clean,
            include_css=not args.js_only,
        )
    except StaticAssetManifestError as exc:
        if args.json:
            print(json.dumps({"success": False, "message": exc.message}, indent=2))
        else:
            print(f"Error: {exc.message}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps({"success": True, **manifest}, indent=2))
    else:
        s = manifest["summary"]
        print("=== Static Asset Minification & SHA-256 Manifest Build ===")
        print(f"Manifest Path   : {manifest['manifest_path']}")
        print(f"Assets Built    : {s['assets_built']}")
        print(
            f"Size Reduction  : {s['total_raw_bytes']} B -> {s['total_minified_bytes']} B "
            f"(-{s['overall_reduction_pct']}%)"
        )
        print(f"Cache-Control   : {manifest['cache_control']}")
        for key, meta in manifest["assets"].items():
            print(f"  - {key} -> {meta['url']} (sha256={meta['short_hash']})")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())