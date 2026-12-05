import ast
import json
from html.parser import HTMLParser
from pathlib import Path

import pytest

from scripts.new_blueprint_module import (
    ScaffoldValidationError,
    main,
    scaffold_blueprint_module,
    validate_snake_case_slug,
)


class _StrictHtmlTagChecker(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.has_csrf_meta = False
        self.has_script_src = False
        self.form_ids: set[str] = set()
        self.label_fors: set[str] = set()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if tag.lower() == "meta" and attr_map.get("name") == "csrf-token":
            self.has_csrf_meta = True
        elif tag.lower() == "script" and attr_map.get("src"):
            self.has_script_src = True
        elif tag.lower() == "label" and attr_map.get("for"):
            self.label_fors.add(attr_map["for"])
        elif tag.lower() in ("input", "select", "textarea") and attr_map.get("id"):
            self.form_ids.add(attr_map["id"])


@pytest.mark.parametrize(
    "bad_slug",
    [
        "",
        "ab",
        "CamelCaseSlug",
        "kebab-case-slug",
        "123_starts_with_digit",
        "double__underscore",
        "trailing_",
        "class",
        "import",
        "../path_traversal",
    ],
)
def test_rejects_invalid_or_reserved_slugs(bad_slug: str):
    with pytest.raises(ScaffoldValidationError):
        validate_snake_case_slug(bad_slug)


def test_generates_six_syntax_valid_files_with_csrf_xss_and_pytest_fixtures(tmp_path: Path):
    summary = scaffold_blueprint_module(
        slug="salary_benchmark",
        root_dir=tmp_path,
        display_title="Salary Benchmark Analyzer",
    )

    assert summary["file_count"] == 6
    assert len(summary["written_files"]) == 6

    expected_paths = [
        "data/salary_benchmark_catalog.json",
        "utils/salary_benchmark_engine.py",
        "blueprints/salary_benchmark.py",
        "templates/salary_benchmark.html",
        "static/js/salary_benchmark.js",
        "tests/test_salary_benchmark.py",
    ]
    assert summary["files"] == expected_paths

    # 1. Validate JSON dataset syntax
    catalog = json.loads((tmp_path / "data/salary_benchmark_catalog.json").read_text(encoding="utf-8"))
    assert catalog["module"] == "salary_benchmark"
    assert len(catalog["items"]) == 1

    # 2. Validate Python AST syntax across utils, blueprints, and tests
    for py_rel in (
        "utils/salary_benchmark_engine.py",
        "blueprints/salary_benchmark.py",
        "tests/test_salary_benchmark.py",
    ):
        src = (tmp_path / py_rel).read_text(encoding="utf-8")
        tree = ast.parse(src, filename=py_rel)
        assert isinstance(tree, ast.Module)

    test_src = (tmp_path / "tests/test_salary_benchmark.py").read_text(encoding="utf-8")
    assert "isolated_salary_benchmark_db" in test_src
    assert "standalone_salary_benchmark_app" in test_src
    assert "monkeypatch.setattr(Config, \"DATABASE_PATH\"" in test_src

    # 3. Validate HTML template CSRF meta tag, script tag, and label wiring
    html_src = (tmp_path / "templates/salary_benchmark.html").read_text(encoding="utf-8")
    checker = _StrictHtmlTagChecker()
    checker.feed(html_src)
    assert checker.has_csrf_meta is True
    assert checker.has_script_src is True
    assert checker.form_ids.issubset(checker.label_fors)

    # 4. Validate JS controller includes CSRF header and escapeHtml XSS helper
    js_src = (tmp_path / "static/js/salary_benchmark.js").read_text(encoding="utf-8")
    assert "X-CSRFToken" in js_src
    assert "function escapeHtml" in js_src


def test_collision_guard_aborts_before_writing_any_files(tmp_path: Path):
    existing_bp = tmp_path / "blueprints" / "offer_compare.py"
    existing_bp.parent.mkdir(parents=True)
    existing_bp.write_text("# pre-existing module\n", encoding="utf-8")

    with pytest.raises(ScaffoldValidationError, match="existing file collision"):
        scaffold_blueprint_module(slug="offer_compare", root_dir=tmp_path)

    # Ensure zero sibling files were created when collision occurred
    assert not (tmp_path / "utils" / "offer_compare_engine.py").exists()
    assert not (tmp_path / "templates" / "offer_compare.html").exists()
    assert not (tmp_path / "tests" / "test_offer_compare.py").exists()
    assert existing_bp.read_text(encoding="utf-8") == "# pre-existing module\n"


def test_cli_entrypoint_dry_run_create_and_error_exit_codes(tmp_path: Path, capsys):
    # Dry run does not write files
    rc_dry = main(["--slug", "campus_tracker", "--root", str(tmp_path), "--dry-run", "--json"])
    assert rc_dry == 0
    dry_out = json.loads(capsys.readouterr().out)
    assert dry_out["success"] is True
    assert dry_out["dry_run"] is True
    assert not (tmp_path / "blueprints" / "campus_tracker.py").exists()

    # Real run creates all 6 files
    rc_create = main(["--slug", "campus_tracker", "--root", str(tmp_path), "--json"])
    assert rc_create == 0
    create_out = json.loads(capsys.readouterr().out)
    assert create_out["success"] is True
    assert len(create_out["written_files"]) == 6

    # Re-running with same slug fails with exit code 1 due to collision
    rc_dup = main(["--slug", "campus_tracker", "--root", str(tmp_path), "--json"])
    assert rc_dup == 1
    dup_out = json.loads(capsys.readouterr().out)
    assert dup_out["success"] is False
    assert "collision" in dup_out["message"]