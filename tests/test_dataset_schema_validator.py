import json
from pathlib import Path

from scripts.validate_json_datasets import main
from utils.dataset_schema_validator import validate_all_json_datasets


def _write_valid_datasets(data_dir: Path) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)

    apt_payload = {
        "schema_version": "1.0",
        "categories": {"percentages_profit_loss": "Percentages & Profit/Loss"},
        "questions": [
            {
                "id": "apt-01",
                "category": "percentages_profit_loss",
                "prompt": "Find net profit %.",
                "options": ["10%", "20%"],
                "correct_index": 0,
                "shortcut_steps": ["Step 1"],
            }
        ],
    }
    (data_dir / "aptitude_question_bank.json").write_text(
        json.dumps(apt_payload), encoding="utf-8"
    )

    rules_payload = {
        "schema_version": "1.0",
        "rules": [
            {
                "id": "service_bond_rule",
                "category": "Bonds",
                "title": "Service Bond",
                "severity": "High",
                "patterns": ["\\bbond\\b"],
                "why_it_matters": "Financial lock-in.",
                "hr_questions": ["Is it prorated?"],
            }
        ],
    }
    (data_dir / "offer_clause_rules.json").write_text(
        json.dumps(rules_payload), encoding="utf-8"
    )


def test_passes_on_valid_utf8_datasets_with_unique_ids_and_required_keys(tmp_path: Path):
    data_dir = tmp_path / "data"
    _write_valid_datasets(data_dir)

    report = validate_all_json_datasets(data_dir)
    assert report["passed"] is True
    assert report["files_scanned"] == 2
    assert report["total_records"] == 2
    assert report["unique_ids_count"] == 2
    assert report["violations_count"] == 0


def test_detects_invalid_json_empty_collections_duplicate_ids_and_missing_keys(tmp_path: Path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()

    # 1. Malformed JSON syntax
    (data_dir / "broken_syntax.json").write_text("{ invalid json,", encoding="utf-8")

    # 2. Invalid UTF-8 bytes
    (data_dir / "broken_utf8.json").write_bytes(b"\xff\xfe\xfd")

    # 3. Empty collection + missing required schema keys + duplicate IDs
    bad_rules = {
        "rules": [
            {
                "id": "dup-rule-1",
                "category": "Notice",
                "title": "Notice Period",
                # Missing severity, patterns, why_it_matters, hr_questions
            },
            {
                "id": "dup-rule-1",
                "category": "Notice",
                "title": "Duplicate Notice",
                "severity": "Low",
                "patterns": ["notice"],
                "why_it_matters": "Delay",
                "hr_questions": ["Buyout?"],
            },
        ]
    }
    (data_dir / "offer_clause_rules.json").write_text(
        json.dumps(bad_rules), encoding="utf-8"
    )

    empty_scenarios = {"scenarios": []}
    (data_dir / "sql_index_scenarios.json").write_text(
        json.dumps(empty_scenarios), encoding="utf-8"
    )

    report = validate_all_json_datasets(data_dir)
    assert report["passed"] is False
    codes = {v["code"] for v in report["violations"]}
    assert "INVALID_JSON_SYNTAX" in codes
    assert "INVALID_UTF8" in codes
    assert "MISSING_ITEM_KEY" in codes
    assert "DUPLICATE_ID" in codes
    assert "EMPTY_COLLECTION" in codes


def test_cli_returns_zero_on_pass_and_nonzero_on_violations_or_missing_dir(tmp_path: Path, capsys):
    data_dir = tmp_path / "data"
    _write_valid_datasets(data_dir)

    rc_pass = main(["--data-dir", str(data_dir), "--json"])
    assert rc_pass == 0
    out_pass = json.loads(capsys.readouterr().out)
    assert out_pass["passed"] is True

    # Introduce duplicate ID across files and verify non-zero exit code 1
    (data_dir / "extra_scenarios.json").write_text(
        json.dumps({"scenarios": [{"id": "apt-01", "title": "Colliding ID"}]}),
        encoding="utf-8",
    )
    rc_fail = main(["--data-dir", str(data_dir), "--json"])
    assert rc_fail == 1
    out_fail = json.loads(capsys.readouterr().out)
    assert out_fail["passed"] is False
    assert any(v["code"] == "CROSS_FILE_DUPLICATE_ID" for v in out_fail["violations"])

    # Missing directory returns exit code 2
    rc_missing = main(["--data-dir", str(tmp_path / "does_not_exist")])
    assert rc_missing == 2