import json
from pathlib import Path

from scripts.audit_blueprint_wiring import audit_blueprint_wiring, main


def _create_valid_blueprint_fixture(
    root: Path,
    slug: str = "sample_feature",
    include_template: bool = True,
    include_js: bool = True,
    include_label: bool = True,
    include_test: bool = True,
) -> None:
    (root / "blueprints").mkdir(parents=True, exist_ok=True)
    (root / "templates").mkdir(parents=True, exist_ok=True)
    (root / "static" / "js").mkdir(parents=True, exist_ok=True)
    (root / "tests").mkdir(parents=True, exist_ok=True)

    bp_code = (
        "from flask import Blueprint, render_template\n"
        f"{slug}_bp = Blueprint('{slug}', __name__)\n\n"
        f"@{slug}_bp.route('/{slug.replace('_', '-')}')\n"
        f"def {slug}_page():\n"
        f"    return render_template('{slug}.html')\n"
    )
    (root / "blueprints" / f"{slug}.py").write_text(bp_code, encoding="utf-8")

    if include_template:
        label_markup = (
            '<label for="queryInput">Search Query</label>\n'
            '<input type="text" id="queryInput" name="query">\n'
            if include_label
            else '<input type="text" id="unlabeledInput" name="query">\n'
        )
        html_code = (
            "<!DOCTYPE html>\n"
            "<html lang=\"en\">\n"
            "<body>\n"
            "  <form>\n"
            f"    {label_markup}"
            '    <input type="hidden" name="csrf" value="abc">\n'
            "  </form>\n"
            f"  <script src=\"{{{{ url_for('static', filename='js/{slug}.js') }}}}\"></script>\n"
            "</body>\n"
            "</html>\n"
        )
        (root / "templates" / f"{slug}.html").write_text(html_code, encoding="utf-8")

    if include_js:
        (root / "static" / "js" / f"{slug}.js").write_text(
            "console.log('ready');\n", encoding="utf-8"
        )

    if include_test:
        (root / "tests" / f"test_{slug}.py").write_text(
            "def test_placeholder():\n    assert True\n", encoding="utf-8"
        )


def test_passes_when_template_script_labels_and_test_file_exist(tmp_path: Path):
    _create_valid_blueprint_fixture(tmp_path, slug="clean_module")

    report = audit_blueprint_wiring(tmp_path)
    assert report["passed"] is True
    assert report["blueprints_scanned"] == 1
    assert report["violations_count"] == 0
    assert report["modules"][0]["has_test_file"] is True


def test_detects_missing_template_missing_script_unlabeled_control_and_missing_test(tmp_path: Path):
    # Blueprint 1: missing template + missing test file
    _create_valid_blueprint_fixture(
        tmp_path,
        slug="broken_missing_tpl",
        include_template=False,
        include_js=False,
        include_test=False,
    )

    # Blueprint 2: template exists, but missing JS script and unlabeled input control
    _create_valid_blueprint_fixture(
        tmp_path,
        slug="broken_html_wiring",
        include_template=True,
        include_js=False,
        include_label=False,
        include_test=True,
    )

    report = audit_blueprint_wiring(tmp_path)
    assert report["passed"] is False
    codes = {v["code"] for v in report["violations"]}
    assert "MISSING_TEMPLATE" in codes
    assert "MISSING_TEST_FILE" in codes
    assert "MISSING_SCRIPT_ASSET" in codes
    assert "UNLABELED_FORM_CONTROL" in codes


def test_cli_entrypoint_returns_zero_on_pass_and_one_on_violations(tmp_path: Path, capsys):
    _create_valid_blueprint_fixture(tmp_path, slug="valid_cli_mod")
    rc_ok = main(["--root", str(tmp_path), "--json"])
    assert rc_ok == 0
    out_ok = json.loads(capsys.readouterr().out)
    assert out_ok["passed"] is True

    # Break JS asset and verify exit code 1
    (tmp_path / "static" / "js" / "valid_cli_mod.js").unlink()
    rc_fail = main(["--root", str(tmp_path), "--json"])
    assert rc_fail == 1
    out_fail = json.loads(capsys.readouterr().out)
    assert out_fail["passed"] is False
    assert out_fail["violations"][0]["code"] == "MISSING_SCRIPT_ASSET"