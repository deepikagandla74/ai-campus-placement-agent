"""
Academic Eligibility Checker Service (utils/academic_eligibility_checker.py)
============================================================================
Evaluates a student's 10th, 12th, and degree percentages, active backlogs,
and branch against data/company_eligibility_criteria.json.

Acceptance rules:
- Every company entry must include a valid YYYY-MM-DD `last_updated` date.
- Missing student or company criteria yield `unknown` (never `eligible`).
- Results state that the placement cell's official criteria always apply.
"""

import datetime
import json
import os
from typing import Any, Dict, List, Optional

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_CRITERIA_PATH = os.path.join(BASE_DIR, "data", "company_eligibility_criteria.json")
OFFICIAL_NOTICE_DEFAULT = (
    "These figures are for quick screening only. "
    "The placement cell's official criteria always apply for every drive."
)

BRANCH_ALIASES = {
    "cs": "CSE",
    "cse": "CSE",
    "computer science": "CSE",
    "computer science and engineering": "CSE",
    "it": "IT",
    "information technology": "IT",
    "ece": "ECE",
    "electronics": "ECE",
    "electronics and communication": "ECE",
    "eee": "EEE",
    "electrical": "EEE",
    "electrical and electronics": "EEE",
    "mech": "MECH",
    "mechanical": "MECH",
    "mechanical engineering": "MECH",
    "civil": "CIVIL",
    "civil engineering": "CIVIL",
    "ai_ds": "AI_DS",
    "aids": "AI_DS",
    "ai & ds": "AI_DS",
    "ai/ds": "AI_DS",
    "artificial intelligence and data science": "AI_DS",
}


def normalize_branch(branch: Optional[str]) -> Optional[str]:
    if not branch or not isinstance(branch, str):
        return None
    cleaned = " ".join(branch.strip().split()).lower()
    if not cleaned:
        return None
    return BRANCH_ALIASES.get(cleaned, branch.strip().upper())


def _parse_float(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (ValueError, TypeError):
        return None


def _parse_int(value: Any) -> Optional[int]:
    if value is None or value == "":
        return None
    try:
        return int(float(value))
    except (ValueError, TypeError):
        return None


def validate_company_entries(companies: List[Dict[str, Any]]) -> None:
    """Validate that every company entry has a valid YYYY-MM-DD last_updated date."""
    for idx, company in enumerate(companies):
        name = company.get("name") or f"entry#{idx}"
        last_updated = company.get("last_updated")
        if not last_updated or not isinstance(last_updated, str) or not last_updated.strip():
            raise ValueError(f"Company '{name}' is missing required 'last_updated' date.")
        try:
            datetime.date.fromisoformat(last_updated.strip())
        except ValueError as exc:
            raise ValueError(
                f"Company '{name}' has invalid 'last_updated' date '{last_updated}' (expected YYYY-MM-DD)."
            ) from exc


def load_eligibility_criteria(data_path: Optional[str] = None) -> Dict[str, Any]:
    """Load and validate company eligibility criteria from JSON data file."""
    target_path = data_path or DEFAULT_CRITERIA_PATH
    with open(target_path, "r", encoding="utf-8") as fh:
        payload = json.load(fh)
    companies = payload.get("companies") or []
    validate_company_entries(companies)
    return {
        "official_notice": payload.get("official_notice") or OFFICIAL_NOTICE_DEFAULT,
        "companies": companies,
    }


def evaluate_company_entry(
    company: Dict[str, Any],
    student_academic: Dict[str, Any],
) -> Dict[str, Any]:
    """Evaluate one company's eligibility criteria against a student's academic values."""
    tenth = _parse_float(student_academic.get("tenth_pct"))
    twelfth = _parse_float(student_academic.get("twelfth_pct"))
    degree = _parse_float(student_academic.get("degree_pct"))
    backlogs = _parse_int(student_academic.get("active_backlogs"))
    branch = normalize_branch(student_academic.get("branch"))

    min_tenth = _parse_float(company.get("min_tenth_pct"))
    min_twelfth = _parse_float(company.get("min_twelfth_pct"))
    min_degree = _parse_float(company.get("min_degree_pct"))
    max_backlogs = _parse_int(company.get("max_active_backlogs"))
    raw_branches = company.get("allowed_branches") or []
    allowed_branches = [normalize_branch(b) or str(b).upper() for b in raw_branches if b]

    failures: List[str] = []
    missing_fields: List[str] = []

    if min_tenth is None or tenth is None:
        missing_fields.append("10th percentage")
    elif tenth < min_tenth:
        failures.append(f"10th percentage {tenth:g}% is below minimum {min_tenth:g}%")

    if min_twelfth is None or twelfth is None:
        missing_fields.append("12th percentage")
    elif twelfth < min_twelfth:
        failures.append(f"12th percentage {twelfth:g}% is below minimum {min_twelfth:g}%")

    if min_degree is None or degree is None:
        missing_fields.append("Degree percentage")
    elif degree < min_degree:
        failures.append(f"Degree percentage {degree:g}% is below minimum {min_degree:g}%")

    if max_backlogs is None or backlogs is None:
        missing_fields.append("Active backlogs")
    elif backlogs > max_backlogs:
        failures.append(
            f"{backlogs} active backlog(s) exceeds maximum allowed ({max_backlogs})"
        )

    if not allowed_branches or branch is None:
        missing_fields.append("Branch")
    elif branch not in allowed_branches:
        failures.append(
            f"Branch '{branch}' is not in allowed branches ({', '.join(allowed_branches)})"
        )

    if failures:
        status = "not_eligible"
        reason = "; ".join(failures)
    elif missing_fields:
        status = "unknown"
        reason = f"Missing data for: {', '.join(missing_fields)}"
    else:
        status = "eligible"
        reason = "Meets 10th, 12th, degree, backlog, and branch criteria."

    return {
        "name": company.get("name", ""),
        "role": company.get("role", ""),
        "status": status,
        "eligible": status == "eligible",
        "reason": reason,
        "min_tenth_pct": min_tenth,
        "min_twelfth_pct": min_twelfth,
        "min_degree_pct": min_degree,
        "max_active_backlogs": max_backlogs,
        "backlog_policy": company.get("backlog_policy", ""),
        "allowed_branches": allowed_branches,
        "last_updated": company.get("last_updated", ""),
    }


def evaluate_student_eligibility(
    student_academic: Dict[str, Any],
    data_path: Optional[str] = None,
    companies: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Evaluate student academic details across all configured companies."""
    if companies is not None:
        validate_company_entries(companies)
        official_notice = OFFICIAL_NOTICE_DEFAULT
        company_list = companies
    else:
        loaded = load_eligibility_criteria(data_path=data_path)
        official_notice = loaded["official_notice"]
        company_list = loaded["companies"]

    results = [evaluate_company_entry(comp, student_academic) for comp in company_list]
    eligible_list = [r for r in results if r["status"] == "eligible"]
    not_eligible_list = [r for r in results if r["status"] == "not_eligible"]
    unknown_list = [r for r in results if r["status"] == "unknown"]

    return {
        "official_notice": official_notice,
        "results": results,
        "eligible": eligible_list,
        "not_eligible": not_eligible_list,
        "unknown": unknown_list,
        "counts": {
            "total": len(results),
            "eligible": len(eligible_list),
            "not_eligible": len(not_eligible_list),
            "unknown": len(unknown_list),
        },
    }
