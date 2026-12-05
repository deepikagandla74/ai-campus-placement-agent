#!/usr/bin/env python3
"""
AST-based static cross-reference checker for standalone Flask Blueprint modules.

Audits `blueprints/*.py` and their referenced Jinja2 templates to verify:
  1. Every `render_template("<name>.html", ...)` target exists in `templates/`.
  2. Every local `<script src="...">` reference in templates resolves to an existing
     static asset (including Jinja2 `url_for('static', filename='js/...')` tags).
  3. Every interactive HTML form control (`<input>`, `<select>`, `<textarea>`,
     excluding `hidden`, `submit`, `button`, `reset`, `image`) has a matching
     `<label for="...">`, an enclosing `<label>`, or an explicit ARIA label.
  4. Every Blueprint module `blueprints/<slug>.py` has a corresponding test file
     `tests/test_<slug>.py`.
"""

import argparse
import ast
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

NON_LABELED_INPUT_TYPES: Set[str] = {
    "hidden",
    "submit",
    "button",
    "reset",
    "image",
}

URL_FOR_STATIC_RE = re.compile(
    r"""url_for\(\s*['"]static['"]\s*,\s*filename\s*=\s*['"]([^'"]+)['"]\s*\)"""
)


class TemplateWiringHTMLParser(HTMLParser):
    """Parses HTML templates for `<script src="...">` assets and form control labels."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.script_srcs: List[Tuple[int, str]] = []
        self.label_for_targets: Set[str] = set()
        self.controls: List[Dict[str, Any]] = []
        self._label_depth: int = 0

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        tag_lower = tag.lower()
        attr_map: Dict[str, str] = {
            k.lower(): (v if v is not None else "") for k, v in attrs
        }
        line_no, _ = self.getpos()

        if tag_lower == "script" and "src" in attr_map:
            src_val = attr_map["src"].strip()
            if src_val:
                self.script_srcs.append((line_no, src_val))

        elif tag_lower == "label":
            self._label_depth += 1
            for_id = attr_map.get("for", "").strip()
            if for_id:
                self.label_for_targets.add(for_id)

        elif tag_lower in ("input", "select", "textarea"):
            input_type = attr_map.get("type", "text").strip().lower()
            if tag_lower == "input" and input_type in NON_LABELED_INPUT_TYPES:
                return

            self.controls.append(
                {
                    "tag": tag_lower,
                    "type": input_type if tag_lower == "input" else tag_lower,
                    "id": attr_map.get("id", "").strip(),
                    "name": attr_map.get("name", "").strip(),
                    "aria_label": attr_map.get("aria-label", "").strip(),
                    "aria_labelledby": attr_map.get("aria-labelledby", "").strip(),
                    "wrapped_in_label": self._label_depth > 0,
                    "line": line_no,
                }
            )

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "label" and self._label_depth > 0:
            self._label_depth -= 1


def inspect_blueprint_ast(bp_path: Path) -> Dict[str, Any]:
    """
    Parses a Blueprint Python file via `ast.parse` and extracts:
      - `blueprint_names`: names passed as first argument to `Blueprint(...)`
      - `templates`: string literal template paths passed to `render_template(...)`
      - `routes`: route strings passed to `@<bp>.route(...)`
    """
    source = bp_path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(bp_path))

    blueprint_names: List[str] = []
    templates: List[Dict[str, Any]] = []
    routes: List[str] = []

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue

        func_name = ""
        attr_name = ""
        if isinstance(node.func, ast.Name):
            func_name = node.func.id
        elif isinstance(node.func, ast.Attribute):
            attr_name = node.func.attr

        # Detect Blueprint("name", __name__)
        if func_name == "Blueprint" or attr_name == "Blueprint":
            if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                blueprint_names.append(node.args[0].value)

        # Detect render_template("foo.html", ...)
        if func_name == "render_template" or attr_name == "render_template":
            if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                templates.append(
                    {
                        "template_name": node.args[0].value,
                        "line": getattr(node, "lineno", 1),
                    }
                )

        # Detect @bp.route("/path")
        if attr_name == "route":
            if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                routes.append(node.args[0].value)

    return {
        "blueprint_names": blueprint_names,
        "templates": templates,
        "routes": routes,
    }


def _resolve_script_asset_path(
    root_dir: Path,
    raw_src: str,
) -> Optional[Path]:
    """
    Resolves local `<script src="...">` references to an expected file path under `root_dir`.
    Returns `None` for external CDN URLs (`https://...`, `http://...`, `//...`).
    """
    src = raw_src.strip()
    if src.startswith(("http://", "https://", "//")):
        return None

    m = URL_FOR_STATIC_RE.search(src)
    if m:
        rel_static = m.group(1).lstrip("/")
        return root_dir / "static" / rel_static

    if src.startswith("/static/"):
        return root_dir / src.lstrip("/")

    if src.startswith("static/"):
        return root_dir / src

    # Treat bare relative script paths without Jinja expressions as relative to static/js/
    if "{{" not in src and "}}" not in src:
        clean = src.lstrip("/")
        if clean.startswith("js/"):
            return root_dir / "static" / clean
        return root_dir / "static" / "js" / clean

    return None


def inspect_template_wiring(
    root_dir: Path,
    template_path: Path,
) -> Dict[str, Any]:
    """
    Parses an HTML template to verify `<script src="...">` static asset existence
    and form control `<label>` associations.
    """
    html_text = template_path.read_text(encoding="utf-8")
    parser = TemplateWiringHTMLParser()
    parser.feed(html_text)
    parser.close()

    missing_scripts: List[Dict[str, Any]] = []
    checked_scripts: List[str] = []

    for line_no, raw_src in parser.script_srcs:
        resolved = _resolve_script_asset_path(root_dir, raw_src)
        if resolved is None:
            continue
        checked_scripts.append(raw_src)
        if not resolved.exists() or not resolved.is_file():
            missing_scripts.append(
                {
                    "line": line_no,
                    "raw_src": raw_src,
                    "expected_path": resolved.relative_to(root_dir).as_posix(),
                }
            )

    unlabeled_controls: List[Dict[str, Any]] = []
    for ctrl in parser.controls:
        ctrl_id = ctrl["id"]
        has_matching_for = bool(ctrl_id) and (ctrl_id in parser.label_for_targets)
        has_wrapping_label = bool(ctrl["wrapped_in_label"])
        has_aria = bool(ctrl["aria_label"]) or bool(ctrl["aria_labelledby"])

        if not (has_matching_for or has_wrapping_label or has_aria):
            unlabeled_controls.append(
                {
                    "line": ctrl["line"],
                    "tag": ctrl["tag"],
                    "type": ctrl["type"],
                    "id": ctrl_id,
                    "name": ctrl["name"],
                }
            )

    return {
        "checked_scripts": checked_scripts,
        "missing_scripts": missing_scripts,
        "total_controls": len(parser.controls),
        "unlabeled_controls": unlabeled_controls,
    }


def audit_blueprint_wiring(root_dir: Path) -> Dict[str, Any]:
    """
    Audits all `blueprints/*.py` files under `root_dir` for:
      1. Missing Jinja2 templates in `templates/`
      2. Missing `<script src="...">` JS assets in `static/js/`
      3. Form controls without a matching `<label>` or ARIA label
      4. Missing unit test files in `tests/test_<slug>.py`
    """
    base = Path(root_dir).resolve()
    blueprints_dir = base / "blueprints"
    templates_dir = base / "templates"
    tests_dir = base / "tests"

    if not blueprints_dir.exists() or not blueprints_dir.is_dir():
        raise ValueError(f"Blueprints directory not found: {blueprints_dir}")

    bp_files = sorted(
        p for p in blueprints_dir.glob("*.py") if p.name != "__init__.py"
    )

    violations: List[Dict[str, Any]] = []
    module_reports: List[Dict[str, Any]] = []
    seen_routes: Dict[str, str] = {}

    for bp_file in bp_files:
        slug = bp_file.stem
        ast_info = inspect_blueprint_ast(bp_file)
        bp_rel = bp_file.relative_to(base).as_posix()

        # Check duplicate route registrations across Blueprints
        for route_str in ast_info["routes"]:
            if route_str in seen_routes and seen_routes[route_str] != bp_rel:
                violations.append(
                    {
                        "code": "DUPLICATE_ROUTE",
                        "blueprint": bp_rel,
                        "detail": (
                            f"Route '{route_str}' is declared in both '{seen_routes[route_str]}' and '{bp_rel}'."
                        ),
                    }
                )
            seen_routes[route_str] = bp_rel

        # Check corresponding test file tests/test_<slug>.py
        expected_test = tests_dir / f"test_{slug}.py"
        has_test_file = expected_test.exists() and expected_test.is_file()
        if not has_test_file:
            violations.append(
                {
                    "code": "MISSING_TEST_FILE",
                    "blueprint": bp_rel,
                    "detail": f"Expected unit test suite 'tests/test_{slug}.py' does not exist.",
                }
            )

        # Check referenced Jinja2 templates and their JS + form label wiring
        template_checks: List[Dict[str, Any]] = []
        for tpl_ref in ast_info["templates"]:
            tpl_name = tpl_ref["template_name"]
            tpl_path = templates_dir / tpl_name
            if not tpl_path.exists() or not tpl_path.is_file():
                violations.append(
                    {
                        "code": "MISSING_TEMPLATE",
                        "blueprint": bp_rel,
                        "line": tpl_ref["line"],
                        "detail": f"Referenced template 'templates/{tpl_name}' does not exist.",
                    }
                )
                template_checks.append(
                    {
                        "template": tpl_name,
                        "exists": False,
                        "missing_scripts": [],
                        "unlabeled_controls": [],
                    }
                )
                continue

            html_audit = inspect_template_wiring(base, tpl_path)
            for ms in html_audit["missing_scripts"]:
                violations.append(
                    {
                        "code": "MISSING_SCRIPT_ASSET",
                        "blueprint": bp_rel,
                        "template": f"templates/{tpl_name}",
                        "line": ms["line"],
                        "detail": (
                            f"Script asset '{ms['raw_src']}' (expected '{ms['expected_path']}') does not exist."
                        ),
                    }
                )

            for uc in html_audit["unlabeled_controls"]:
                ident = uc["id"] or uc["name"] or f"line {uc['line']}"
                violations.append(
                    {
                        "code": "UNLABELED_FORM_CONTROL",
                        "blueprint": bp_rel,
                        "template": f"templates/{tpl_name}",
                        "line": uc["line"],
                        "detail": (
                            f"Form control <{uc['tag']}> ({ident}) at line {uc['line']} has no matching <label>."
                        ),
                    }
                )

            template_checks.append(
                {
                    "template": tpl_name,
                    "exists": True,
                    **html_audit,
                }
            )

        module_reports.append(
            {
                "slug": slug,
                "blueprint_file": bp_rel,
                "blueprint_names": ast_info["blueprint_names"],
                "routes_count": len(ast_info["routes"]),
                "has_test_file": has_test_file,
                "expected_test_file": f"tests/test_{slug}.py",
                "templates": template_checks,
            }
        )

    return {
        "workspace_root": str(base),
        "blueprints_scanned": len(bp_files),
        "violations_count": len(violations),
        "passed": len(violations) == 0,
        "violations": violations,
        "modules": module_reports,
    }


def render_audit_report_text(report: Dict[str, Any]) -> str:
    status_tag = "PASS" if report["passed"] else "FAIL"
    lines: List[str] = [
        f"=== Blueprint Wiring & Accessibility Audit [{status_tag}] ===",
        f"Workspace Root     : {report['workspace_root']}",
        f"Blueprints Scanned : {report['blueprints_scanned']}",
        f"Violations Found   : {report['violations_count']}",
        "",
    ]

    if report["violations"]:
        lines.append("Violations:")
        for v in report["violations"]:
            loc = v.get("template") or v.get("blueprint", "")
            lines.append(f"  - [{v['code']}] ({loc}) {v['detail']}")
    else:
        lines.append("All Blueprint templates, static JS assets, form labels, and test files verified.")

    return "\n".join(lines)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "AST-based cross-reference auditor verifying Blueprint templates, static JS scripts, "
            "HTML form control labels, and corresponding pytest modules."
        )
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path("."),
        help="Repository root directory containing blueprints/, templates/, static/, and tests/.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        default=False,
        help="Emit machine-readable JSON audit report.",
    )

    args = parser.parse_args(argv)
    try:
        report = audit_blueprint_wiring(root_dir=args.root)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(render_audit_report_text(report))

    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())