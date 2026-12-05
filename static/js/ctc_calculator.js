document.addEventListener("DOMContentLoaded", () => {
  const form = document.getElementById("ctcCalculatorForm");
  const alertBanner = document.getElementById("ctcAlertBanner");
  const exportMdBtn = document.getElementById("btnExportCtcMarkdown");
  const exportCsvBtn = document.getElementById("btnExportCtcCsv");

  function getCsrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") : "";
  }

  function escapeHtml(val) {
    const div = document.createElement("div");
    div.textContent = val == null ? "" : String(val);
    return div.innerHTML;
  }

  function formatInr(val, decimals = 0) {
    return Number(val || 0).toLocaleString("en-IN", {
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
    });
  }

  function showBanner(type, message) {
    if (!alertBanner) return;
    alertBanner.className = `alert alert-${type}`;
    alertBanner.textContent = message;
  }

  function collectPayload(format) {
    return {
      company_name: document.getElementById("ctcCompanyName")?.value || "Target Employer",
      ctc_lpa: parseFloat(document.getElementById("ctcTotalLpa")?.value || "12.0"),
      joining_bonus_lpa: parseFloat(document.getElementById("ctcJoiningBonusLpa")?.value || "0"),
      variable_pct: parseFloat(document.getElementById("ctcVariablePct")?.value || "10"),
      basic_pct: parseFloat(document.getElementById("ctcBasicPct")?.value || "50"),
      pf_mode: document.getElementById("ctcPfMode")?.value || "twelve_pct_basic",
      professional_tax_monthly: parseFloat(document.getElementById("ctcProfTax")?.value || "200"),
      financial_year: document.getElementById("ctcFinancialYear")?.value || "FY 2025-26",
      ...(format ? { format } : {}),
    };
  }

  function renderBreakdown(bd) {
    if (!bd) return;
    const s = bd.summary;

    document.getElementById("kpiMonthlyInHand").textContent = `₹${formatInr(s.monthly_post_deduction_in_hand_inr)}`;
    document.getElementById("kpiMonthlyPreTax").textContent = `₹${formatInr(s.monthly_pre_tax_fixed_inr)}`;
    document.getElementById("kpiFixedAnnualGross").textContent = `₹${formatInr(s.fixed_annual_gross_inr)}`;
    document.getElementById("kpiFixedSharePct").textContent = `${s.fixed_share_of_ctc_pct}% of headline CTC`;
    document.getElementById("kpiMonthlyDeductions").textContent = `₹${formatInr(s.monthly_total_deductions_inr)}`;

    const tbody = document.getElementById("ctcLineItemsBody");
    if (tbody) {
      tbody.innerHTML = (bd.line_items || [])
        .map(
          (item) => `
          <tr>
            <td class="small fw-semibold">${escapeHtml(item.component)}</td>
            <td><span class="badge bg-light text-dark border">${escapeHtml(item.category)}</span></td>
            <td class="text-end font-monospace small">${formatInr(item.annual_inr, 2)}</td>
            <td class="text-end font-monospace small">${formatInr(item.monthly_inr, 2)}</td>
          </tr>`
        )
        .join("");
    }

    const footer = document.getElementById("ctcDeductionsFooter");
    if (footer) {
      footer.innerHTML = `
        <strong>Deduction & Tax Notes:</strong>
        Standard Deduction (New Regime): <strong>₹${formatInr(s.standard_deduction_inr)}</strong> •
        Employee PF: <strong>₹${formatInr(s.monthly_employee_pf_inr)}/mo</strong> •
        Professional Tax: <strong>₹${formatInr(s.monthly_professional_tax_inr)}/mo</strong> •
        Est. Income Tax: <strong>₹${formatInr(s.monthly_income_tax_inr)}/mo</strong>`;
    }
    const assumptions = bd.tax_assumptions || {};
    const yearSelect = document.getElementById("ctcFinancialYear");
    if (yearSelect && bd.financial_year) yearSelect.value = bd.financial_year;

    const yearLabel = document.getElementById("ctcFinancialYearLabel");
    const standardDeduction = document.getElementById("ctcStandardDeduction");
    const rebateLimit = document.getElementById("ctcRebateLimit");
    const maximumRebate = document.getElementById("ctcMaximumRebate");
    const slabBoundaries = document.getElementById("ctcTaxSlabBoundaries");

    if (yearLabel) yearLabel.textContent = bd.financial_year || "";
    if (standardDeduction) standardDeduction.textContent = `\u20B9${formatInr(assumptions.standard_deduction_inr || 0)}`;
    if (rebateLimit) rebateLimit.textContent = `\u20B9${formatInr(assumptions.rebate_limit_inr || 0)}`;
    if (maximumRebate) maximumRebate.textContent = `\u20B9${formatInr(assumptions.maximum_rebate_inr || 0)}`;
    if (slabBoundaries) {
      let previousLimit = 0;
      const slabs = assumptions.slabs || [];
      slabBoundaries.textContent = slabs.map((slab) => {
        const upper = slab.upper_limit_inr;
        const range = upper === null
          ? `Above \u20B9${formatInr(previousLimit)}`
          : previousLimit === 0
            ? `Up to \u20B9${formatInr(upper)}`
            : `\u20B9${formatInr(previousLimit + 1)}?\u20B9${formatInr(upper)}`;
        if (upper !== null) previousLimit = upper;
        return `${range}: ${slab.rate_pct}%`;
      }).join("; ");
    }
  }

  async function recalculate() {
    const resp = await fetch("/api/ctc-calculator/breakdown", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...(getCsrfToken() ? { "X-CSRFToken": getCsrfToken() } : {}),
      },
      body: JSON.stringify(collectPayload()),
    });
    const data = await resp.json();
    if (!resp.ok || !data.success) {
      showBanner("danger", data.message || "Could not calculate CTC breakdown.");
      return;
    }
    if (alertBanner) alertBanner.classList.add("d-none");
    renderBreakdown(data.breakdown);
  }

  async function downloadExport(format) {
    const resp = await fetch("/api/ctc-calculator/export", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...(getCsrfToken() ? { "X-CSRFToken": getCsrfToken() } : {}),
      },
      body: JSON.stringify(collectPayload(format)),
    });
    if (!resp.ok) {
      const err = await resp.json().catch(() => ({}));
      showBanner("danger", err.message || "Could not export CTC breakdown.");
      return;
    }

    const blob = await resp.blob();
    const url = window.URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = format === "csv" ? "ctc_salary_breakdown.csv" : "ctc_salary_breakdown.md";
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.URL.revokeObjectURL(url);
  }

  const financialYearSelect = document.getElementById("ctcFinancialYear");
  if (financialYearSelect) financialYearSelect.addEventListener("change", recalculate);

  if (form) {
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      await recalculate();
    });
  }

  if (exportMdBtn) exportMdBtn.addEventListener("click", () => downloadExport("markdown"));
  if (exportCsvBtn) exportCsvBtn.addEventListener("click", () => downloadExport("csv"));
});