from typing import Any, Dict, List
from flask import Blueprint, jsonify, render_template, request

perf_ui_sandbox_bp = Blueprint("perf_ui_sandbox", __name__)

BRANCHES = ("CSE", "IT", "AI&DS", "ECE")
COMPANIES = (
    "Atlassian",
    "Barclays",
    "PubMatic",
    "PhonePe",
    "Razorpay",
    "NVIDIA",
    "Deutsche Bank",
    "Mastercard",
)
STATUSES = ("Offer Extended", "Technical Round 2", "OA Cleared", "Shortlisted")


def generate_sandbox_placement_records(
    total: int = 5000,
    query: str = "",
    branch: str = "ALL",
) -> List[Dict[str, Any]]:
    bounded_total = max(100, min(25000, int(total)))
    clean_q = (query or "").strip().lower()
    clean_branch = (branch or "ALL").strip().upper()

    results: List[Dict[str, Any]] = []
    for idx in range(1, bounded_total + 1):
        rec_branch = BRANCHES[idx % len(BRANCHES)]
        if clean_branch not in ("", "ALL") and rec_branch != clean_branch:
            continue

        company = COMPANIES[idx % len(COMPANIES)]
        roll_no = f"BE26{(idx % 900) + 100:03d}"
        status = STATUSES[idx % len(STATUSES)]
        cgpa = round(6.8 + ((idx * 7) % 31) * 0.1, 2)
        ctc_lpa = round(10.0 + ((idx * 3) % 36) * 0.5, 1)

        if clean_q:
            haystack = f"{roll_no} {rec_branch} {company} {status}".lower()
            if clean_q not in haystack:
                continue

        results.append(
            {
                "id": idx,
                "roll_no": roll_no,
                "branch": rec_branch,
                "cgpa": cgpa,
                "company": company,
                "ctc_lpa": ctc_lpa,
                "status": status,
            }
        )

    return results


@perf_ui_sandbox_bp.route("/perf-ui-sandbox", methods=["GET"])
def perf_ui_sandbox_page():
    return render_template("perf_ui_sandbox.html", branches=BRANCHES)


@perf_ui_sandbox_bp.route("/api/perf-ui-sandbox/items", methods=["GET"])
def api_perf_ui_sandbox_items():
    raw_total = request.args.get("total", "5000")
    try:
        total_int = int(raw_total)
    except (TypeError, ValueError):
        return jsonify({"success": False, "message": "total must be an integer between 100 and 25000."}), 400

    if not (100 <= total_int <= 25000):
        return jsonify({"success": False, "message": "total must be between 100 and 25000."}), 400

    query = request.args.get("q", "")
    branch = request.args.get("branch", "ALL")
    items = generate_sandbox_placement_records(total=total_int, query=query, branch=branch)

    return (
        jsonify(
            {
                "success": True,
                "total_requested": total_int,
                "matched_count": len(items),
                "items": items,
            }
        ),
        200,
    )