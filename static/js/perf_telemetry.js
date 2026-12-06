document.addEventListener("DOMContentLoaded", () => {
    const autoRefreshToggle = document.getElementById("toggleTelemetryAutoRefresh");
    const refreshNowBtn = document.getElementById("btnRefreshTelemetryNow");
    const resetBtn = document.getElementById("btnResetTelemetryRing");
    const alertBanner = document.getElementById("telemetryAlertBanner");
    const tableBody = document.getElementById("telemetryRoutesTableBody");

    let pollTimerId = null;

    function getCsrfToken() {
        const meta = document.querySelector('meta[name="csrf-token"]');
        return meta ? meta.getAttribute("content") : "";
    }

    function escapeHtml(val) {
        const div = document.createElement("div");
        div.textContent = val == null ? "" : String(val);
        return div.innerHTML;
    }

    function showBanner(type, message) {
        if (!alertBanner) return;
        alertBanner.className = `alert alert-${type}`;
        alertBanner.textContent = message;
    }

    function renderStatusBadges(statusCounts) {
        const entries = Object.entries(statusCounts || {});
        if (!entries.length) return '<span class="text-muted">-</span>';
        return entries
            .map(([code, cnt]) => {
                let cls = "bg-secondary";
                if (code.startsWith("2")) cls = "bg-success";
                else if (code.startsWith("4")) cls = "bg-warning text-dark";
                else if (code.startsWith("5")) cls = "bg-danger";
                return `<span class="badge ${cls} me-1">${escapeHtml(code)}: ${cnt}</span>`;
            })
            .join("");
    }

    function renderSnapshot(tel) {
        if (!tel) return;
        const s = tel.summary;
        document.getElementById("kpiTelTotalRequests").textContent = String(s.total_requests);
        document.getElementById(
            "kpiTelPercentiles"
        ).textContent = `${s.p50_ms} / ${s.p95_ms} / ${s.p99_ms} ms`;

        const sc = s.status_classes || {};
        document.getElementById(
            "kpiTelStatusClasses"
        ).textContent = `2xx:${sc["2xx"] || 0} | 4xx:${sc["4xx"] || 0} | 5xx:${sc["5xx"] || 0}`;
        document.getElementById("kpiTelAllocDelta").textContent = `${s.avg_alloc_delta_kib} KiB`;

        const tsEl = document.getElementById("telUpdatedTimestamp");
        if (tsEl) tsEl.textContent = `Updated: ${tel.generated_at_utc}`;

        if (!tableBody) return;
        const routes = tel.routes || [];
        if (!routes.length) {
            tableBody.innerHTML =
                '<tr><td colspan="8" class="text-center text-muted py-3">No route telemetry captured yet.</td></tr>';
            return;
        }

        tableBody.innerHTML = routes
            .map(
                (r) => `
        <tr>
          <td class="font-monospace fw-semibold">${escapeHtml(r.route_key)}</td>
          <td class="text-end font-monospace">${r.total_requests}</td>
          <td class="text-end font-monospace">${r.p50_ms}</td>
          <td class="text-end font-monospace fw-bold">${r.p95_ms}</td>
          <td class="text-end font-monospace text-danger">${r.p99_ms}</td>
          <td class="font-monospace">${renderStatusBadges(r.status_counts)}</td>
          <td class="text-end font-monospace">${r.avg_alloc_delta_kib}</td>
          <td class="text-end font-monospace">${r.max_peak_alloc_kib}</td>
        </tr>`
            )
            .join("");
    }

    async function fetchMetrics() {
        const resp = await fetch("/api/perf-telemetry/metrics");
        const data = await resp.json();
        if (resp.ok && data.success) {
            renderSnapshot(data.telemetry);
        }
    }

    function startAutoRefresh() {
        if (pollTimerId) return;
        pollTimerId = setInterval(() => {
            fetchMetrics().catch(() => { });
        }, 3000);
    }

    function stopAutoRefresh() {
        if (pollTimerId) {
            clearInterval(pollTimerId);
            pollTimerId = null;
        }
    }

    if (autoRefreshToggle) {
        autoRefreshToggle.addEventListener("change", () => {
            if (autoRefreshToggle.checked) startAutoRefresh();
            else stopAutoRefresh();
        });
        if (autoRefreshToggle.checked) startAutoRefresh();
    }

    if (refreshNowBtn) {
        refreshNowBtn.addEventListener("click", () => fetchMetrics());
    }

    if (resetBtn) {
        resetBtn.addEventListener("click", async () => {
            const resp = await fetch("/api/perf-telemetry/reset", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    ...(getCsrfToken() ? { "X-CSRFToken": getCsrfToken() } : {}),
                },
                body: JSON.stringify({}),
            });
            const data = await resp.json();
            if (resp.ok && data.success) {
                renderSnapshot(data.telemetry);
                showBanner("info", "Reset telemetry ring buffers.");
            }
        });
    }
});