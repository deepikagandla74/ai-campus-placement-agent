#!/usr/bin/env python3
"""
Zero-dependency Python CLI scaffolder for standalone Flask Blueprint modules.

Generates a complete, lint-clean 6-file plug-and-play module:
  1. data/<slug>_catalog.json
  2. utils/<slug>_engine.py
  3. blueprints/<slug>.py
  4. templates/<slug>.html
  5. static/js/<slug>.js
  6. tests/test_<slug>.py

Validates `--slug` (`snake_case`), checks for existing file collisions before
writing any bytes to disk, and pre-wires defensive CSRF `<meta>` / `X-CSRFToken`
headers, client-side DOM XSS escaping (`escapeHtml`), and an isolated `pytest`
fixture.
"""

import argparse
import json
import keyword
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

SNAKE_CASE_SLUG_RE = re.compile(r"^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$")


class ScaffoldValidationError(Exception):
    """Raised when CLI slug input or target file collision checks fail."""

    def __init__(self, message: str, exit_code: int = 1):
        super().__init__(message)
        self.message = message
        self.exit_code = exit_code


def validate_snake_case_slug(raw_slug: str) -> str:
    slug = (raw_slug or "").strip()
    if not slug:
        raise ScaffoldValidationError("Module `--slug` is required (e.g., `resume_metrics`).")
    if len(slug) < 3 or len(slug) > 48:
        raise ScaffoldValidationError(
            f"Slug '{slug}' must be between 3 and 48 characters long."
        )
    if not SNAKE_CASE_SLUG_RE.match(slug):
        raise ScaffoldValidationError(
            f"Invalid slug '{slug}'. Must be lowercase snake_case "
            "(letters, digits, single underscores; e.g., `salary_benchmark`)."
        )
    if keyword.iskeyword(slug):
        raise ScaffoldValidationError(
            f"Slug '{slug}' is a reserved Python keyword and cannot be used as a module name."
        )
    return slug


def slug_to_pascal_case(slug: str) -> str:
    return "".join(part.capitalize() for part in slug.split("_") if part)


def slug_to_title(slug: str) -> str:
    return " ".join(part.capitalize() for part in slug.split("_") if part)


def slug_to_kebab(slug: str) -> str:
    return slug.replace("_", "-")


def build_scaffold_files(
    slug: str,
    display_title: Optional[str] = None,
) -> Dict[str, str]:
    clean_slug = validate_snake_case_slug(slug)
    pascal_name = slug_to_pascal_case(clean_slug)
    kebab_route = slug_to_kebab(clean_slug)
    title = (display_title or "").strip() or f"{slug_to_title(clean_slug)} Workbench"
    error_cls = f"{pascal_name}Error"
    bp_var = f"{clean_slug}_bp"

    catalog_json = json.dumps(
        {
            "schema_version": "1.0",
            "module": clean_slug,
            "items": [
                {
                    "id": f"{clean_slug}-01",
                    "title": f"{slug_to_title(clean_slug)} Baseline Rule",
                    "category": "Core",
                    "summary": "Deterministic evaluation benchmark entry.",
                }
            ],
        },
        indent=2,
    ) + "\n"

    engine_py = f'''import json
import os
from typing import Any, Dict, List, Optional


class {error_cls}(Exception):
    """Raised when {clean_slug} input fails validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def load_{clean_slug}_catalog(catalog_path: Optional[str] = None) -> Dict[str, Any]:
    path = catalog_path or os.path.join("data", "{clean_slug}_catalog.json")
    if not os.path.exists(path):
        raise {error_cls}(
            f"Catalog dataset not found at '{{path}}'.",
            status_code=500,
        )
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def evaluate_{clean_slug}_input(
    raw_query: str,
    catalog_path: Optional[str] = None,
) -> Dict[str, Any]:
    cleaned = (raw_query or "").strip()
    if len(cleaned) < 2:
        raise {error_cls}("Please enter at least 2 characters to evaluate.")
    if len(cleaned) > 2000:
        raise {error_cls}("Input exceeds maximum allowed length of 2,000 characters.")

    catalog = load_{clean_slug}_catalog(catalog_path=catalog_path)
    items: List[Dict[str, Any]] = catalog.get("items", [])
    tokens = [tok for tok in cleaned.lower().split() if tok]

    matched = [
        item
        for item in items
        if any(
            tok in f"{{item.get('title', '')}} {{item.get('summary', '')}}".lower()
            for tok in tokens
        )
    ]

    return {{
        "query": cleaned,
        "token_count": len(tokens),
        "total_catalog_items": len(items),
        "matched_count": len(matched),
        "matched_items": matched if matched else items[:3],
    }}
'''

    blueprint_py = f'''from flask import Blueprint, jsonify, render_template, request

from utils.{clean_slug}_engine import (
    {error_cls},
    evaluate_{clean_slug}_input,
    load_{clean_slug}_catalog,
)

{bp_var} = Blueprint("{clean_slug}", __name__)


@{bp_var}.route("/{kebab_route}", methods=["GET"])
def {clean_slug}_page():
    catalog = load_{clean_slug}_catalog()
    return render_template(
        "{clean_slug}.html",
        page_title="{title}",
        items=catalog.get("items", []),
    )


@{bp_var}.route("/api/{kebab_route}/items", methods=["GET"])
def api_get_{clean_slug}_items():
    catalog = load_{clean_slug}_catalog()
    return jsonify({{"success": True, "items": catalog.get("items", [])}}), 200


@{bp_var}.route("/api/{kebab_route}/evaluate", methods=["POST"])
def api_evaluate_{clean_slug}():
    payload = request.get_json(silent=True) or {{}}
    raw_query = str(payload.get("query") or "")
    try:
        result = evaluate_{clean_slug}_input(raw_query=raw_query)
        return jsonify({{"success": True, "result": result}}), 200
    except {error_cls} as exc:
        return jsonify({{"success": False, "message": exc.message}}), exc.status_code
'''

    template_html = f'''<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <meta name="csrf-token" content="{{{{ csrf_token() if csrf_token is defined else '' }}}}">
  <title>{title}</title>
  <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/css/bootstrap.min.css" rel="stylesheet">
  <link href="{{{{ url_for('static', filename='css/style.css') }}}}" rel="stylesheet">
</head>
<body>
  <nav class="navbar navbar-expand-lg border-bottom mb-4">
    <div class="container">
      <a class="navbar-brand fw-bold" href="/">AI Campus Placement Agent</a>
      <div class="d-flex flex-wrap gap-2">
        <a href="/" class="btn btn-outline-secondary btn-sm">Home</a>
        <a href="/{kebab_route}" class="btn btn-primary btn-sm">{title}</a>
      </div>
    </div>
  </nav>

  <main class="container pb-5">
    <div class="mb-4">
      <h1 class="h3 mb-1">{title}</h1>
      <p class="text-muted mb-0">
        Standalone plug-and-play Blueprint module with CSRF protection and XSS-safe rendering.
      </p>
    </div>

    <div id="{clean_slug}AlertBanner" class="alert d-none" role="status" aria-live="polite"></div>

    <section class="card shadow-sm mb-4">
      <div class="card-header">
        <h2 class="h5 mb-0">1. Evaluate Input</h2>
      </div>
      <div class="card-body">
        <form id="{clean_slug}Form" class="row g-2 align-items-end">
          <div class="col-md-9">
            <label for="{clean_slug}QueryInput" class="form-label small fw-semibold">
              Query or Keyword <span class="text-danger">*</span>
            </label>
            <input
              type="text"
              class="form-control form-control-sm"
              id="{clean_slug}QueryInput"
              name="query"
              placeholder="Enter keywords to evaluate..."
              required>
          </div>
          <div class="col-md-3 d-grid">
            <button type="submit" id="btnRun{pascal_name}" class="btn btn-primary btn-sm">
              Run Evaluation
            </button>
          </div>
        </form>
      </div>
    </section>

    <section class="card shadow-sm" aria-live="polite">
      <div class="card-header">
        <h2 class="h5 mb-0">2. Results</h2>
      </div>
      <div class="card-body vstack gap-2" id="{clean_slug}ResultsContainer">
        {{% for item in items %}}
        <div class="border rounded p-2 bg-body-tertiary small">
          <strong>{{{{ item.title }}}}</strong>
          <span class="badge bg-secondary ms-1">{{{{ item.category }}}}</span>
          <div class="text-muted">{{{{ item.summary }}}}</div>
        </div>
        {{% endfor %}}
      </div>
    </section>
  </main>

  <script src="{{{{ url_for('static', filename='js/{clean_slug}.js') }}}}"></script>
</body>
</html>
'''

    client_js = f'''document.addEventListener("DOMContentLoaded", () => {{
  const form = document.getElementById("{clean_slug}Form");
  const queryInput = document.getElementById("{clean_slug}QueryInput");
  const alertBanner = document.getElementById("{clean_slug}AlertBanner");
  const resultsContainer = document.getElementById("{clean_slug}ResultsContainer");

  function getCsrfToken() {{
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") : "";
  }}

  function escapeHtml(val) {{
    const div = document.createElement("div");
    div.textContent = val == null ? "" : String(val);
    return div.innerHTML;
  }}

  function showBanner(type, message) {{
    if (!alertBanner) return;
    alertBanner.className = `alert alert-${{type}}`;
    alertBanner.textContent = message;
  }}

  if (form) {{
    form.addEventListener("submit", async (e) => {{
      e.preventDefault();
      const query = queryInput ? queryInput.value : "";

      const resp = await fetch("/api/{kebab_route}/evaluate", {{
        method: "POST",
        headers: {{
          "Content-Type": "application/json",
          ...(getCsrfToken() ? {{ "X-CSRFToken": getCsrfToken() }} : {{}}),
        }},
        body: JSON.stringify({{ query }}),
      }});
      const data = await resp.json();

      if (!resp.ok || !data.success) {{
        showBanner("danger", data.message || "Validation error.");
        return;
      }}

      if (alertBanner) alertBanner.classList.add("d-none");
      const items = (data.result && data.result.matched_items) || [];
      if (resultsContainer) {{
        resultsContainer.innerHTML = items
          .map(
            (item) => `
            <div class="border rounded p-2 bg-body-tertiary small">
              <strong>${{escapeHtml(item.title)}}</strong>
              <span class="badge bg-secondary ms-1">${{escapeHtml(item.category)}}</span>
              <div class="text-muted">${{escapeHtml(item.summary)}}</div>
            </div>`
          )
          .join("");
      }}
    }});
  }}
}});
'''

    test_py = f'''import tempfile
from pathlib import Path

import pytest
from flask import Flask

from blueprints.{clean_slug} import {bp_var}
from config import Config
from utils.{clean_slug}_engine import (
    {error_cls},
    evaluate_{clean_slug}_input,
)


@pytest.fixture
def isolated_{clean_slug}_db(monkeypatch):
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "test_{clean_slug}.db"
        monkeypatch.setattr(Config, "DATABASE_PATH", str(db_path))
        yield str(db_path)


@pytest.fixture
def standalone_{clean_slug}_app(isolated_{clean_slug}_db):
    test_app = Flask(__name__, template_folder="../templates")
    test_app.config["TESTING"] = True
    test_app.secret_key = "test-{kebab_route}-secret"
    test_app.register_blueprint({bp_var})
    return test_app


def test_{clean_slug}_engine_evaluates_and_validates():
    res = evaluate_{clean_slug}_input("baseline")
    assert res["matched_count"] >= 1

    with pytest.raises({error_cls}, match="at least 2 characters"):
        evaluate_{clean_slug}_input("")


def test_{clean_slug}_blueprint_routes(standalone_{clean_slug}_app):
    client = standalone_{clean_slug}_app.test_client()

    page = client.get("/{kebab_route}")
    assert page.status_code == 200
    assert "{title}" in page.get_data(as_text=True)

    api_resp = client.post("/api/{kebab_route}/evaluate", json={{"query": "baseline"}})
    assert api_resp.status_code == 200
    body = api_resp.get_json()
    assert body["success"] is True
    assert body["result"]["matched_count"] >= 1
'''

    return {
        f"data/{clean_slug}_catalog.json": catalog_json,
        f"utils/{clean_slug}_engine.py": engine_py,
        f"blueprints/{clean_slug}.py": blueprint_py,
        f"templates/{clean_slug}.html": template_html,
        f"static/js/{clean_slug}.js": client_js,
        f"tests/test_{clean_slug}.py": test_py,
    }


def scaffold_blueprint_module(
    slug: str,
    root_dir: Path = Path("."),
    display_title: Optional[str] = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """
    Validates `slug` and checks all 6 target files for collisions under `root_dir`
    before writing any files. Raises `ScaffoldValidationError` if any target file
    already exists so partial scaffolds are never left behind.
    """
    clean_slug = validate_snake_case_slug(slug)
    base = Path(root_dir).resolve()
    planned_files = build_scaffold_files(clean_slug, display_title=display_title)

    collisions: List[str] = [
        rel_path
        for rel_path in planned_files
        if (base / rel_path).exists()
    ]
    if collisions:
        raise ScaffoldValidationError(
            "Aborted scaffolding due to existing file collision(s): "
            + ", ".join(collisions)
        )

    written_files: List[str] = []
    if not dry_run:
        for rel_path, content in planned_files.items():
            target = base / rel_path