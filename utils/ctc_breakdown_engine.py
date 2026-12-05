import csv
import io
from datetime import datetime, timezone
from typing import Any, Dict, List, Tuple

EDUCATIONAL_ESTIMATE_DISCLAIMER = (
    "Educational Estimate Only — Not Tax, Legal, or Financial Advice: This CTC breakdown uses "
    "illustrative Indian payroll conventions (New Tax Regime ₹75,000 Standard Deduction, EPF, "
    "notional 4.81% Gratuity, and Professional Tax) solely to help graduating students compare "
    "campus offers. Actual monthly take-home pay depends on your employer's exact salary "
    "annexure, perquisites, state Professional Tax rules, and statutory tax slabs."
)

FINANCIAL_YEAR_ASSUMPTIONS = {
    "FY 2024-25": {
        "standard_deduction_inr": 75000.0,
        "rebate_limit_inr": 700000.0,
        "maximum_rebate_inr": 25000.0,
        "slabs": [
            (300000.0, 0.00), (700000.0, 0.05),
            (1000000.0, 0.10), (1200000.0, 0.15),
            (1500000.0, 0.20), (float("inf"), 0.30),
        ],
    },
    "FY 2025-26": {
        "standard_deduction_inr": 75000.0,
        "rebate_limit_inr": 1200000.0,
        "maximum_rebate_inr": 60000.0,
        "slabs": [
            (400000.0, 0.00), (800000.0, 0.05),
            (1200000.0, 0.10), (1600000.0, 0.15),
            (2000000.0, 0.20), (2400000.0, 0.25),
            (float("inf"), 0.30),
        ],
    },
}

DEFAULT_FINANCIAL_YEAR = "FY 2025-26"

STATUTORY_EPF_MONTHLY_CAP_INR = 1800.0
GRATUITY_RATE_ON_BASIC = 0.0481  # 15 / (26 * 12) ≈ 4.8077%


class CTCCalculatorError(Exception):
    """Raised when CTC breakdown inputs fail validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _parse_bounded_float(
    raw: Any,
    label: str,
    low: float,
    high: float,
    default: float,
) -> float:
    if raw is None or str(raw).strip() == "":
        return default
    try:
        val = float(raw)
    except (TypeError, ValueError) as exc:
        raise CTCCalculatorError(f"{label} must be a valid number.") from exc
    if not (low <= val <= high):
        raise CTCCalculatorError(f"{label} must be between {low} and {high}.")
    return val


def _estimate_new_regime_annual_tax(
    taxable_income: float,
    financial_year: str = DEFAULT_FINANCIAL_YEAR,
) -> float:
    """Estimate new-regime tax, rebate, marginal relief and cess."""
    assumptions = FINANCIAL_YEAR_ASSUMPTIONS.get(financial_year)
    if assumptions is None:
        raise CTCCalculatorError("Unsupported financial year.")

    tax = 0.0
    previous_limit = 0.0
    for upper_limit, rate in assumptions["slabs"]:
        if taxable_income <= previous_limit:
            break
        taxable_band = min(taxable_income, upper_limit) - previous_limit
        tax += taxable_band * rate
        previous_limit = upper_limit

    rebate_limit = assumptions["rebate_limit_inr"]
    maximum_rebate = assumptions["maximum_rebate_inr"]
    if taxable_income <= rebate_limit:
        tax = max(0.0, tax - maximum_rebate)
    else:
        tax = min(tax, taxable_income - rebate_limit)

    return round(tax * 1.04, 2)



def calculate_indian_ctc_breakdown(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Breaks down an annual Indian campus CTC (in LPA) into:
      - Variable / Performance Bonus & One-Time Joining Bonus
      - Employer PF Contribution (12% of Basic or statutory ₹1,800/mo ceiling)
      - Notional Statutory Gratuity (4.81% of Basic)
      - Fixed Annual Gross & Special Allowances
      - Monthly Pre-Tax Fixed Pay vs. Post-Deduction Estimated Monthly Take-Home
        (after Employee EPF, Professional Tax, and New-Regime Income Tax + ₹75,000 Standard Deduction)
    """
    if not isinstance(payload, dict):
        raise CTCCalculatorError("Invalid CTC breakdown payload.")

    financial_year = str(
        payload.get("financial_year") or DEFAULT_FINANCIAL_YEAR
    ).strip()
    if financial_year not in FINANCIAL_YEAR_ASSUMPTIONS:
        raise CTCCalculatorError("Unsupported financial year.")
    tax_assumptions = FINANCIAL_YEAR_ASSUMPTIONS[financial_year]

    company_name = str(payload.get("company_name") or "Target Employer").strip()[:120]
    ctc_lpa = _parse_bounded_float(
        payload.get("ctc_lpa"), "Total CTC (LPA)", 1.0, 500.0, 12.0
    )
    basic_pct_of_fixed = _parse_bounded_float(
        payload.get("basic_pct"), "Basic % of Fixed CTC", 30.0, 70.0, 50.0
    )
    variable_pct_of_ctc = _parse_bounded_float(
        payload.get("variable_pct"), "Variable Bonus % of CTC", 0.0, 50.0, 10.0
    )
    joining_bonus_lpa = _parse_bounded_float(
        payload.get("joining_bonus_lpa"), "One-Time Joining Bonus (LPA)", 0.0, 100.0, 0.0
    )
    insurance_annual = _parse_bounded_float(
        payload.get("insurance_annual"), "Employer Medical Insurance (INR/yr)", 0.0, 200000.0, 12000.0
    )
    prof_tax_monthly = _parse_bounded_float(
        payload.get("professional_tax_monthly"), "Monthly Professional Tax (INR)", 0.0, 1000.0, 200.0
    )

    pf_mode = str(payload.get("pf_mode") or "twelve_pct_basic").strip().lower()
    if pf_mode not in ("twelve_pct_basic", "statutory_cap"):
        raise CTCCalculatorError("pf_mode must be 'twelve_pct_basic' or 'statutory_cap'.")

    total_ctc_inr = round(ctc_lpa * 100000.0, 2)
    joining_bonus_inr = round(joining_bonus_lpa * 100000.0, 2)
    variable_bonus_inr = round(total_ctc_inr * (variable_pct_of_ctc / 100.0), 2)

    if joining_bonus_inr + variable_bonus_inr + insurance_annual >= total_ctc_inr * 0.85:
        raise CTCCalculatorError(
            "Variable bonus, joining bonus, and insurance cannot exceed 85% of total CTC."
        )

    # Fixed CTC pool = Total CTC - Variable Bonus - One-Time Joining Bonus - Employer Insurance
    fixed_ctc_pool = max(
        0.0,
        total_ctc_inr - variable_bonus_inr - joining_bonus_inr - insurance_annual,
    )

    # Solve algebraically for Fixed Annual Gross (`F`):
    # Basic = b * F, Gratuity = 0.0481 * b * F
    # Employer PF = 0.12 * b * F (if uncapped) OR 21,600 (if statutory ₹1,800/mo cap)
    b_ratio = basic_pct_of_fixed / 100.0
    if pf_mode == "twelve_pct_basic":
        divisor = 1.0 + b_ratio * (0.12 + GRATUITY_RATE_ON_BASIC)
        fixed_annual_gross = fixed_ctc_pool / divisor
        basic_annual = fixed_annual_gross * b_ratio
        employer_pf_annual = basic_annual * 0.12
    else:
        employer_pf_annual = STATUTORY_EPF_MONTHLY_CAP_INR * 12.0
        divisor = 1.0 + b_ratio * GRATUITY_RATE_ON_BASIC
        fixed_annual_gross = max(0.0, (fixed_ctc_pool - employer_pf_annual) / divisor)
        basic_annual = fixed_annual_gross * b_ratio

    gratuity_annual = basic_annual * GRATUITY_RATE_ON_BASIC
    hra_annual = basic_annual * 0.40
    special_allowance_annual = max(0.0, fixed_annual_gross - basic_annual - hra_annual)

    # Employee deductions (matching EPF + Professional Tax + Estimated New Regime Income Tax)
    employee_pf_annual = employer_pf_annual
    prof_tax_annual = prof_tax_monthly * 12.0

    # Taxable salary on fixed gross after ₹75,000 Standard Deduction & Professional Tax
    standard_deduction_applied = min(fixed_annual_gross, tax_assumptions["standard_deduction_inr"])
    net_taxable_fixed_income = max(
        0.0,
        fixed_annual_gross - standard_deduction_applied - prof_tax_annual,
    )
    estimated_annual_income_tax = _estimate_new_regime_annual_tax(net_taxable_fixed_income, financial_year)

    # Monthly cashflow figures
    monthly_pre_tax_fixed = round(fixed_annual_gross / 12.0, 2)
    monthly_employee_pf = round(employee_pf_annual / 12.0, 2)
    monthly_income_tax = round(estimated_annual_income_tax / 12.0, 2)
    monthly_total_deductions = round(
        monthly_employee_pf + prof_tax_monthly + monthly_income_tax, 2
    )
    monthly_post_deduction_in_hand = round(
        max(0.0, monthly_pre_tax_fixed - monthly_total_deductions), 2
    )

    fixed_share_of_ctc_pct = round((fixed_annual_gross / total_ctc_inr) * 100.0, 1)

    line_items: List[Dict[str, Any]] = [
        {
            "component": "Basic Salary",
            "category": "Fixed Gross (Cash)",
            "annual_inr": round(basic_annual, 2),
            "monthly_inr": round(basic_annual / 12.0, 2),
        },
        {
            "component": "House Rent Allowance (HRA — 40% of Basic)",
            "category": "Fixed Gross (Cash)",
            "annual_inr": round(hra_annual, 2),
            "monthly_inr": round(hra_annual / 12.0, 2),
        },
        {
            "component": "Special & Flexible Allowances",
            "category": "Fixed Gross (Cash)",
            "annual_inr": round(special_allowance_annual, 2),
            "monthly_inr": round(special_allowance_annual / 12.0, 2),
        },
        {
            "component": "Employer PF Contribution (Retiral)",
            "category": "Non-Cash CTC Component",
            "annual_inr": round(employer_pf_annual, 2),
            "monthly_inr": round(employer_pf_annual / 12.0, 2),
        },
        {
            "component": "Statutory Gratuity Provision (4.81% of Basic)",
            "category": "Non-Cash CTC Component",
            "annual_inr": round(gratuity_annual, 2),
            "monthly_inr": round(gratuity_annual / 12.0, 2),
        },
        {
            "component": "Employer Group Medical Insurance",
            "category": "Non-Cash CTC Component",
            "annual_inr": round(insurance_annual, 2),
            "monthly_inr": round(insurance_annual / 12.0, 2),
        },
        {
            "component": f"Performance / Variable Bonus ({variable_pct_of_ctc:.1f}%)",
            "category": "Variable / Conditional Pay",
            "annual_inr": round(variable_bonus_inr, 2),
            "monthly_inr": round(variable_bonus_inr / 12.0, 2),
        },
        {
            "component": "One-Time Joining / Relocation Bonus",
            "category": "One-Time Conditional Pay",
            "annual_inr": round(joining_bonus_inr, 2),
            "monthly_inr": 0.0,
        },
    ]

    return {
        "disclaimer": EDUCATIONAL_ESTIMATE_DISCLAIMER,
        "is_educational_estimate": True,
        "company_name": company_name,
        "financial_year": financial_year,
        "tax_assumptions": {
            "standard_deduction_inr": tax_assumptions["standard_deduction_inr"],
            "rebate_limit_inr": tax_assumptions["rebate_limit_inr"],
            "maximum_rebate_inr": tax_assumptions["maximum_rebate_inr"],
            "slab_boundaries_inr": [
                limit for limit, _ in tax_assumptions["slabs"]
                if limit != float("inf")
            ],
            "slabs": [
                {
                    "upper_limit_inr": limit if limit != float("inf") else None,
                    "rate_pct": rate * 100,
                }
                for limit, rate in tax_assumptions["slabs"]
            ],
        },
        "inputs": {
            "financial_year": financial_year,
            "ctc_lpa": ctc_lpa,
            "basic_pct": basic_pct_of_fixed,
            "variable_pct": variable_pct_of_ctc,
            "joining_bonus_lpa": joining_bonus_lpa,
            "pf_mode": pf_mode,
            "professional_tax_monthly": prof_tax_monthly,
        },
        "summary": {
            "total_ctc_inr": total_ctc_inr,
            "fixed_annual_gross_inr": round(fixed_annual_gross, 2),
            "fixed_share_of_ctc_pct": fixed_share_of_ctc_pct,
            "employer_pf_annual_inr": round(employer_pf_annual, 2),
            "gratuity_annual_inr": round(gratuity_annual, 2),
            "variable_bonus_annual_inr": round(variable_bonus_inr, 2),
            "joining_bonus_inr": round(joining_bonus_inr, 2),
            "standard_deduction_inr": round(standard_deduction_applied, 2),
            "net_taxable_fixed_income_inr": round(net_taxable_fixed_income, 2),
            "estimated_annual_income_tax_inr": round(estimated_annual_income_tax, 2),
            "monthly_pre_tax_fixed_inr": monthly_pre_tax_fixed,
            "monthly_employee_pf_inr": monthly_employee_pf,
            "monthly_professional_tax_inr": round(prof_tax_monthly, 2),
            "monthly_income_tax_inr": monthly_income_tax,
            "monthly_total_deductions_inr": monthly_total_deductions,
            "monthly_post_deduction_in_hand_inr": monthly_post_deduction_in_hand,
        },
        "line_items": line_items,
    }


def export_ctc_breakdown(
    breakdown: Dict[str, Any],
    export_format: str = "markdown",
) -> Tuple[str, str, str]:
    clean_fmt = (export_format or "markdown").strip().lower()
    s = breakdown["summary"]
    company = breakdown["company_name"]
    disclaimer = breakdown["disclaimer"]

    if clean_fmt in ("md", "markdown"):
        lines: List[str] = [
            f"# Indian CTC & Monthly Take-Home Salary Breakdown — {company}",
            "",
            f"> **{disclaimer}**",
            "",
            f"- **Financial Year:** {breakdown['financial_year']}",
            f"- **Headline Annual CTC:** ₹{s['total_ctc_inr']:,.2f} ({breakdown['inputs']['ctc_lpa']:.2f} LPA)",
            f"- **Fixed Annual Gross:** ₹{s['fixed_annual_gross_inr']:,.2f} ({s['fixed_share_of_ctc_pct']}% of CTC)",
            f"- **Estimated Monthly Pre-Tax Fixed:** ₹{s['monthly_pre_tax_fixed_inr']:,.2f}",
            f"- **Estimated Monthly Post-Deduction In-Hand:** **₹{s['monthly_post_deduction_in_hand_inr']:,.2f}**",
            f"- **Generated At:** {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
            "",
            "## CTC Component Annexure",
            "",
            "| Salary Component | Category | Annual (INR) | Monthly (INR) |",
            "| :--- | :--- | ---: | ---: |",
        ]
        for item in breakdown["line_items"]:
            lines.append(
                f"| {item['component']} | {item['category']} | ₹{item['annual_inr']:,.2f} | ₹{item['monthly_inr']:,.2f} |"
            )

        lines.extend(
            [
                "",
                "## Monthly Deductions & New-Regime Tax Summary",
                "",
                f"- **New-Regime Standard Deduction Applied:** ₹{s['standard_deduction_inr']:,.2f} / year",
                f"- **Employee EPF Deduction:** ₹{s['monthly_employee_pf_inr']:,.2f} / month",
                f"- **Professional Tax Deduction:** ₹{s['monthly_professional_tax_inr']:,.2f} / month",
                f"- **Estimated Income Tax (TDS):** ₹{s['monthly_income_tax_inr']:,.2f} / month (₹{s['estimated_annual_income_tax_inr']:,.2f} / year)",
                f"- **Net Estimated Monthly Take-Home:** **₹{s['monthly_post_deduction_in_hand_inr']:,.2f}**",
                "",
            ]
        )
        return (
            "\n".join(lines),
            "text/markdown; charset=utf-8",
            "ctc_salary_breakdown.md",
        )

    if clean_fmt == "csv":
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["Disclaimer", disclaimer])
        writer.writerow(["Financial Year", breakdown["financial_year"]])
        writer.writerow(["Company", company, "Headline CTC (INR)", s["total_ctc_inr"]])
        writer.writerow([])
        writer.writerow(["Component", "Category", "Annual_INR", "Monthly_INR"])
        for item in breakdown["line_items"]:
            writer.writerow(
                [item["component"], item["category"], item["annual_inr"], item["monthly_inr"]]
            )
        writer.writerow([])
        writer.writerow(["Summary Metric", "Amount_INR"])
        writer.writerow(["Fixed Annual Gross", s["fixed_annual_gross_inr"]])
        writer.writerow(["Employer PF (Annual)", s["employer_pf_annual_inr"]])
        writer.writerow(["Statutory Gratuity (Annual)", s["gratuity_annual_inr"]])
        writer.writerow(["Variable Bonus (Annual)", s["variable_bonus_annual_inr"]])
        writer.writerow(["Standard Deduction (Annual)", s["standard_deduction_inr"]])
        writer.writerow(["Estimated Monthly Pre-Tax Fixed", s["monthly_pre_tax_fixed_inr"]])
        writer.writerow(["Estimated Monthly Post-Deduction In-Hand", s["monthly_post_deduction_in_hand_inr"]])

        return (
            output.getvalue(),
            "text/csv; charset=utf-8",
            "ctc_salary_breakdown.csv",
        )

    raise CTCCalculatorError("Export format must be either 'markdown' or 'csv'.")