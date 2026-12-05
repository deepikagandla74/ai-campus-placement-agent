import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

KNOWN_COLLECTION_KEYS: Tuple[str, ...] = (
    "scenarios",
    "questions",
    "rules",
    "patterns",
    "templates",
)

KNOWN_DATASET_CONTRACTS: Dict[str, Dict[str, Any]] = {
    "aptitude_question_bank.json": {
        "root_required": ("categories", "questions"),
        "collection_key": "questions",
        "item_required": ("id", "category", "prompt", "options", "correct_index", "shortcut_steps"),
    },
    "concurrency_scenarios.json": {
        "root_required": ("categories", "scenarios"),
        "collection_key": "scenarios",
        "item_required": (
            "id",
            "category",
            "title",
            "python_buggy",
            "java_buggy",
            "question",
            "options",
            "correct_index",
            "python_fixed",
            "java_fixed",
        ),
    },
    "offer_clause_rules.json": {
        "root_required": ("rules",),
        "collection_key": "rules",
        "item_required": ("id", "category", "title", "severity", "patterns", "why_it_matters", "hr_questions"),
    },
    "sql_index_scenarios.json": {
        "root_required": ("scenarios",),
        "collection_key": "scenarios",
        "item_required": ("id", "title", "schema_sql", "target_query", "canonical_index_sql", "explanation"),
    },
    "linux_cli_scenarios.json": {
        "root_required": ("scenarios",),
        "collection_key": "scenarios",
        "item_required": ("id", "title", "prompt", "canonical_command", "flag_breakdown"),
    },
    "oop_design_patterns.json": {
        "root_required": ("patterns",),
        "collection_key": "patterns",
        "item_required": ("id", "name", "category", "python_before", "python_after", "java_before", "java_after"),
    },
    "followup_email_templates.json": {
        "root_required": ("templates",),
        "collection_key": "templates",
        "item_required": ("id", "label", "subject_template", "body_template"),
    },
}


class DatasetValidationError(Exception):
    """Raised when the target dataset directory cannot be inspected."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def _detect_collection_key(filename: str, payload: Dict[str, Any]) -> Optional[str]:
    contract = KNOWN_DATASET_CONTRACTS.get(filename)
    if contract and contract.get("collection_key"):
        return str(contract["collection_key"])

    for candidate in KNOWN_COLLECTION_KEYS:
        if candidate in payload:
            return candidate
    return None


def validate_single_dataset_file(
    file_path: Path,
    global_seen_ids: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """
    Validates a single JSON dataset file for:
      1. Valid UTF-8 decoding and JSON object syntax
      2. Required root schema keys
      3. Non-empty collection list (`scenarios`, `questions`, `rules`, `patterns`, `templates`)
      4. Required item keys and non-empty string/list fields
      5. Unique `id` values both within the file and across `global_seen_ids`
    """
    fname = file_path.name
    violations: List[Dict[str, Any]] = []

    try:
        raw_text = file_path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        violations.append(
            {
                "file": fname,
                "code": "INVALID_UTF8",
                "detail": f"File is not valid UTF-8: {exc}",
            }
        )
        return {
            "file": fname,
            "passed": False,
            "collection_key": None,
            "item_count": 0,
            "violations": violations,
        }

    try:
        parsed = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        violations.append(
            {
                "file": fname,
                "code": "INVALID_JSON_SYNTAX",
                "detail": f"JSON parse error at line {exc.lineno}, column {exc.colno}: {exc.msg}",
            }
        )
        return {
            "file": fname,
            "passed": False,
            "collection_key": None,
            "item_count": 0,
            "violations": violations,
        }

    if not isinstance(parsed, dict) or len(parsed) == 0:
        violations.append(
            {
                "file": fname,
                "code": "INVALID_ROOT_OBJECT",
                "detail": "Top-level JSON value must be a non-empty object (`{...}`).",
            }
        )
        return {
            "file": fname,
            "passed": False,
            "collection_key": None,
            "item_count": 0,
            "violations": violations,
        }

    contract = KNOWN_DATASET_CONTRACTS.get(fname, {})
    for root_key in contract.get("root_required", ()):
        if root_key not in parsed:
            violations.append(
                {
                    "file": fname,
                    "code": "MISSING_ROOT_KEY",
                    "detail": f"Missing required root schema key '{root_key}'.",
                }
            )
        elif isinstance(parsed[root_key], (dict, list)) and len(parsed[root_key]) == 0:
            violations.append(
                {
                    "file": fname,
                    "code": "EMPTY_ROOT_COLLECTION",
                    "detail": f"Root schema key '{root_key}' must not be empty.",
                }
            )

    collection_key = _detect_collection_key(fname, parsed)
    if not collection_key or collection_key not in parsed:
        violations.append(
            {
                "file": fname,
                "code": "MISSING_COLLECTION_KEY",
                "detail": (
                    "Expected a collection key (`scenarios`, `questions`, `rules`, `patterns`, or `templates`)."
                ),
            }
        )
        return {
            "file": fname,
            "passed": False,
            "collection_key": None,
            "item_count": 0,
            "violations": violations,
        }

    items = parsed[collection_key]
    if not isinstance(items, list) or len(items) == 0:
        violations.append(
            {
                "file": fname,
                "code": "EMPTY_COLLECTION",
                "detail": f"Collection '{collection_key}' must be a non-empty list.",
            }
        )
        return {
            "file": fname,
            "passed": False,
            "collection_key": collection_key,
            "item_count": 0,
            "violations": violations,
        }

    required_item_keys: Sequence[str] = contract.get("item_required", ("id",))
    local_seen_ids: Set[str] = set()

    for idx, entry in enumerate(items):
        if not isinstance(entry, dict):
            violations.append(
                {
                    "file": fname,
                    "code": "INVALID_ITEM_TYPE",
                    "detail": f"{collection_key}[{idx}] must be a JSON object.",
                }
            )
            continue

        # Check required item keys
        for req_k in required_item_keys:
            if req_k not in entry:
                violations.append(
                    {
                        "file": fname,
                        "code": "MISSING_ITEM_KEY",
                        "detail": f"{collection_key}[{idx}] (id='{entry.get('id', '?')}') is missing required key '{req_k}'.",
                    }
                )
            else:
                val = entry[req_k]
                if isinstance(val, str) and not val.strip():
                    violations.append(
                        {
                            "file": fname,
                            "code": "EMPTY_REQUIRED_STRING",
                            "detail": f"{collection_key}[{idx}] (id='{entry.get('id', '?')}') has blank string for '{req_k}'.",
                        }
                    )
                elif isinstance(val, list) and len(val) == 0:
                    violations.append(
                        {
                            "file": fname,
                            "code": "EMPTY_REQUIRED_LIST",
                            "detail": f"{collection_key}[{idx}] (id='{entry.get('id', '?')}') has empty list for '{req_k}'.",
                        }
                    )

        # Validate `id` uniqueness within file and across global dataset registry
        raw_id = entry.get("id")
        if raw_id is None or not str(raw_id).strip():
            violations.append(
                {
                    "file": fname,
                    "code": "MISSING_ID",
                    "detail": f"{collection_key}[{idx}] is missing a non-empty 'id' field.",
                }
            )
        else:
            clean_id = str(raw_id).strip()
            if clean_id in local_seen_ids:
                violations.append(
                    {
                        "file": fname,
                        "code": "DUPLICATE_ID",
                        "detail": f"Duplicate id '{clean_id}' found within '{fname}' ({collection_key}[{idx}]).",
                    }
                )
            elif global_seen_ids is not None and clean_id in global_seen_ids:
                other_file = global_seen_ids[clean_id]
                violations.append(
                    {
                        "file": fname,
                        "code": "CROSS_FILE_DUPLICATE_ID",
                        "detail": (
                            f"Duplicate id '{clean_id}' in '{fname}' collides with '{other_file}'."
                        ),
                    }
                )
            else:
                local_seen_ids.add(clean_id)
                if global_seen_ids is not None:
                    global_seen_ids[clean_id] = fname

        # Validate MCQ options & correct_index bounds when present
        if "options" in entry and "correct_index" in entry:
            opts = entry["options"]
            c_idx = entry["correct_index"]
            if not isinstance(opts, list) or len(opts) < 2:
                violations.append(
                    {
                        "file": fname,
                        "code": "INVALID_OPTIONS_LIST",
                        "detail": f"{collection_key}[{idx}] (id='{entry.get('id', '?')}') must have at least 2 options.",
                    }
                )
            elif not isinstance(c_idx, int) or isinstance(c_idx, bool) or not (0 <= c_idx < len(opts)):
                violations.append(
                    {
                        "file": fname,
                        "code": "OUT_OF_RANGE_CORRECT_INDEX",
                        "detail": (
                            f"{collection_key}[{idx}] (id='{entry.get('id', '?')}') has invalid correct_index={c_idx} "
                            f"for {len(opts)} options."
                        ),
                    }
                )

    return {
        "file": fname,
        "passed": len(violations) == 0,
        "collection_key": collection_key,
        "item_count": len(items),
        "violations": violations,
    }


def validate_all_json_datasets(
    data_dir: Path,
    require_non_empty_dir: bool = True,
) -> Dict[str, Any]:
    """
    Scans all `data/*.json` files inside `data_dir` and returns a structured
    validation report with per-file summaries and aggregated violations.
    """
    target_dir = Path(data_dir).resolve()
    if not target_dir.exists() or not target_dir.is_dir():
        raise DatasetValidationError(f"Dataset directory does not exist: {target_dir}")

    json_files = sorted(target_dir.glob("*.json"))
    all_violations: List[Dict[str, Any]] = []
    file_reports: List[Dict[str, Any]] = []
    global_seen_ids: Dict[str, str] = {}

    if require_non_empty_dir and not json_files:
        all_violations.append(
            {
                "file": str(target_dir.name),
                "code": "NO_JSON_DATASETS_FOUND",
                "detail": f"No *.json dataset files found in '{target_dir}'.",
            }
        )

    for jf in json_files:
        rep = validate_single_dataset_file(jf, global_seen_ids=global_seen_ids)
        file_reports.append(rep)
        all_violations.extend(rep["violations"])

    total_records = sum(int(r["item_count"]) for r in file_reports)

    return {
        "data_dir": str(target_dir),
        "files_scanned": len(json_files),
        "total_records": total_records,
        "unique_ids_count": len(global_seen_ids),
        "violations_count": len(all_violations),
        "passed": len(all_violations) == 0,
        "violations": all_violations,
        "files": file_reports,
    }


def render_dataset_validation_text(report: Dict[str, Any]) -> str:
    badge = "PASS" if report["passed"] else "FAIL"
    lines: List[str] = [
        f"=== JSON Dataset Schema & Integrity Audit [{badge}] ===",
        f"Dataset Directory : {report['data_dir']}",
        f"Files Scanned     : {report['files_scanned']}",
        f"Total Records     : {report['total_records']} ({report['unique_ids_count']} unique IDs)",
        f"Violations Found  : {report['violations_count']}",
        "",
    ]

    if report["files"]:
        lines.append("Per-File Summary:")
        for f in report["files"]:
            mark = "[OK]  " if f["passed"] else "[FAIL]"
            col = f["collection_key"] or "none"
            lines.append(f"  {mark} {f['file']} ({col}: {f['item_count']} items)")

    if report["violations"]:
        lines.extend(["", "Violations:"])
        for v in report["violations"]:
            lines.append(f"  - [{v['code']}] ({v['file']}) {v['detail']}")

    return "\n".join(lines)