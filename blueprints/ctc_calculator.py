from flask import Blueprint, Response, jsonify, render_template, request

from utils.ctc_breakdown_engine import (
    EDUCATIONAL_ESTIMATE_DISCLAIMER,
    DEFAULT_FINANCIAL_YEAR,
    FINANCIAL_YEAR_ASSUMPTIONS,
    CTCCalculatorError,
    calculate_indian_ctc_breakdown,
    export_ctc_breakdown,
)

ctc_calculator_bp = Blueprint("ctc_calculator", __name__)


@ctc_calculator_bp.route("/ctc-calculator", methods=["GET"])
def ctc_calculator_page():
    selected_financial_year = request.args.get(
        "financial_year", DEFAULT_FINANCIAL_YEAR
    ).strip()

    if selected_financial_year not in FINANCIAL_YEAR_ASSUMPTIONS:
        selected_financial_year = DEFAULT_FINANCIAL_YEAR

    default_breakdown = calculate_indian_ctc_breakdown(
        {
            "company_name": "Product Tech Offer",
            "ctc_lpa": 12.0,
            "basic_pct": 50.0,
            "variable_pct": 10.0,
            "joining_bonus_lpa": 1.0,
            "pf_mode": "twelve_pct_basic",
            "professional_tax_monthly": 200.0,
            "financial_year": selected_financial_year,
        }
    )

    return render_template(
        "ctc_calculator.html",
        disclaimer=EDUCATIONAL_ESTIMATE_DISCLAIMER,
        breakdown=default_breakdown,
        selected_financial_year=selected_financial_year,
        financial_year_assumptions=FINANCIAL_YEAR_ASSUMPTIONS,
    )


@ctc_calculator_bp.route("/api/ctc-calculator/breakdown", methods=["POST"])
def api_calculate_ctc_breakdown():
    payload = request.get_json(silent=True) or {}
    try:
        result = calculate_indian_ctc_breakdown(payload)
        return jsonify({"success": True, "breakdown": result}), 200
    except CTCCalculatorError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@ctc_calculator_bp.route("/api/ctc-calculator/export", methods=["POST"])
def api_export_ctc_breakdown():
    payload = request.get_json(silent=True) or {}
    fmt = str(payload.get("format") or "markdown")
    try:
        result = calculate_indian_ctc_breakdown(payload)
        content, mimetype, filename = export_ctc_breakdown(result, export_format=fmt)
        return Response(
            content,
            mimetype=mimetype,
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"'
            },
        )
    except CTCCalculatorError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code