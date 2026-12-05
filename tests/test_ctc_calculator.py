import pytest
from flask import Flask

from blueprints.ctc_calculator import ctc_calculator_bp
from utils.ctc_breakdown_engine import (
    CTCCalculatorError,
    calculate_indian_ctc_breakdown,
    export_ctc_breakdown,
    _estimate_new_regime_annual_tax,
)


@pytest.fixture
def standalone_ctc_app():
    test_app = Flask(__name__, template_folder="../templates")
    test_app.config["TESTING"] = True
    test_app.register_blueprint(ctc_calculator_bp)
    return test_app


def test_separates_fixed_gross_pf_gratuity_variable_and_standard_deduction():
    bd = calculate_indian_ctc_breakdown(
        {
            "company_name": "FinTech Corp",
            "ctc_lpa": 12.0,
            "basic_pct": 50.0,
            "variable_pct": 10.0,
            "joining_bonus_lpa": 1.0,
            "pf_mode": "twelve_pct_basic",
            "professional_tax_monthly": 200.0,
        }
    )

    assert bd["is_educational_estimate"] is True
    assert "Educational Estimate Only" in bd["disclaimer"]
    assert "Not Tax" in bd["disclaimer"]

    s = bd["summary"]
    assert s["total_ctc_inr"] == 1200000.0
    assert s["variable_bonus_annual_inr"] == 120000.0
    assert s["joining_bonus_inr"] == 100000.0
    assert s["standard_deduction_inr"] == 75000.0
    # Net taxable fixed income <= â‚¹12L -> Section 87A rebate keeps estimated tax at 0
    assert s["estimated_annual_income_tax_inr"] == 0.0
    assert s["monthly_pre_tax_fixed_inr"] > s["monthly_post_deduction_in_hand_inr"]
    assert s["employer_pf_annual_inr"] > 0
    assert s["gratuity_annual_inr"] > 0


def test_higher_ctc_applies_progressive_tax_and_exports_markdown_and_csv():
    bd = calculate_indian_ctc_breakdown(
        {
            "company_name": "Cloud Hyperscaler",
            "ctc_lpa": 24.0,
            "basic_pct": 50.0,
            "variable_pct": 15.0,
            "joining_bonus_lpa": 2.0,
            "pf_mode": "statutory_cap",
            "professional_tax_monthly": 200.0,
        }
    )

    s = bd["summary"]
    assert s["employer_pf_annual_inr"] == 21600.0
    assert s["estimated_annual_income_tax_inr"] > 0.0

    md_text, md_mime, md_name = export_ctc_breakdown(bd, export_format="markdown")
    assert "text/markdown" in md_mime
    assert md_name == "ctc_salary_breakdown.md"
    assert "Educational Estimate Only" in md_text
    assert "Financial Year:** FY 2025-26" in md_text
    assert "## Monthly Deductions & New-Regime Tax Summary" in md_text

    csv_text, csv_mime, csv_name = export_ctc_breakdown(bd, export_format="csv")
    assert "text/csv" in csv_mime
    assert csv_name == "ctc_salary_breakdown.csv"
    assert "Fixed Annual Gross" in csv_text
    assert "Financial Year,FY 2025-26" in csv_text


def test_validation_guards_reject_out_of_bounds_ctc():
    with pytest.raises(CTCCalculatorError, match="between 1.0 and 500.0"):
        calculate_indian_ctc_breakdown({"ctc_lpa": 0.2})


def test_ctc_calculator_blueprint_routes(standalone_ctc_app):
    client = standalone_ctc_app.test_client()

    page = client.get("/ctc-calculator")
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert "In-Hand Take-Home Salary & CTC Breakdown Calculator (India)" in html
    assert "Educational Estimate Only" in html
    assert "FY 2024-25" in html
    assert "FY 2025-26" in html

    payload = {
        "company_name": "Acme",
        "ctc_lpa": 15.0,
        "variable_pct": 10.0,
        "financial_year": "FY 2024-25",
    }
    calc_resp = client.post("/api/ctc-calculator/breakdown", json=payload)
    assert calc_resp.status_code == 200
    assert calc_resp.get_json()["success"] is True
    assert calc_resp.get_json()["breakdown"]["financial_year"] == "FY 2024-25"

    csv_resp = client.post("/api/ctc-calculator/export", json={**payload, "format": "csv"})
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["Content-Type"]


@pytest.mark.parametrize(
    ("financial_year", "rebate_limit", "maximum_rebate"),
    [
        ("FY 2024-25", 700000.0, 25000.0),
        ("FY 2025-26", 1200000.0, 60000.0),
    ],
)
def test_financial_year_assumptions_and_rebate_thresholds(
    financial_year, rebate_limit, maximum_rebate
):
    bd = calculate_indian_ctc_breakdown(
        {"ctc_lpa": 15.0, "financial_year": financial_year}
    )

    assert bd["financial_year"] == financial_year
    assert bd["inputs"]["financial_year"] == financial_year
    assert bd["tax_assumptions"]["rebate_limit_inr"] == rebate_limit
    assert bd["tax_assumptions"]["maximum_rebate_inr"] == maximum_rebate
    assert bd["tax_assumptions"]["standard_deduction_inr"] == 75000.0

    assert _estimate_new_regime_annual_tax(rebate_limit, financial_year) == 0.0
    assert _estimate_new_regime_annual_tax(rebate_limit + 1, financial_year) == 1.04


def test_fy_2024_25_progressive_tax_and_marginal_relief():
    # At Rs. 9 lakh, FY 2024-25 slab tax is Rs. 40,000; cess is 4%.
    assert _estimate_new_regime_annual_tax(900000.0, "FY 2024-25") == 41600.0


def test_unsupported_financial_year_is_rejected():
    with pytest.raises(CTCCalculatorError, match="Unsupported financial year"):
        calculate_indian_ctc_breakdown(
            {"ctc_lpa": 12.0, "financial_year": "FY 2026-27"}
        )
