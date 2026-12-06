document.addEventListener("DOMContentLoaded", () => {
    const form = document.getElementById("sqliteBenchmarkForm");
    const alertBanner = document.getElementById("sqlitePerfAlertBanner");
    const resultsSection = document.getElementById("sqliteBenchResultsSection");

    function getCsrfToken() {
        const meta = document.querySelector('meta[name="csrf-token"]');
        return meta ? meta.getAttribute("content") : "";
    }

    function showError(message) {
        if (!alertBanner) return;
        alertBanner.className = "alert alert-danger";
        alertBanner.textContent = message;
    }

    function renderModeCard(m) {
        return `
      <ul class="list-group list-group-flush font-monospace">
        <li class="list-group-item px-0 d-flex justify-content-between">
          <span>Throughput:</span>
          <strong>${m.throughput_ops_per_sec} ops/sec</strong>
        </li>
        <li class="list-group-item px-0 d-flex justify-content-between">
          <span>Succeeded / Attempted:</span>
          <strong>${m.total_succeeded_ops} / ${m.total_attempted_ops}</strong>
        </li>
        <li class="list-group-item px-0 d-flex justify-content-between">
          <span>Reads / Writes Committed:</span>
          <strong>${m.successful_reads} R / ${m.successful_writes} W</strong>
        </li>
        <li class="list-group-item px-0 d-flex justify-content-between">
          <span>p50 / p95 Op Latency:</span>
          <strong>${m.p50_op_ms} ms / ${m.p95_op_ms} ms</strong>
        </li>
        <li class="list-group-item px-0 d-flex justify-content-between">
          <span>Wall-Clock Duration:</span>
          <strong>${m.wall_time_ms} ms</strong>
        </li>
      </ul>`;
    }

    if (form) {
        form.addEventListener("submit", async (e) => {
            e.preventDefault();
            const formData = new FormData(form);
            const payload = Object.fromEntries(formData.entries());

            const resp = await fetch("/api/sqlite-perf/benchmark", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    ...(getCsrfToken() ? { "X-CSRFToken": getCsrfToken() } : {}),
                },
                body: JSON.stringify(payload),
            });
            const data = await resp.json();

            if (!resp.ok || !data.success) {
                showError(data.message || "Could not run SQLite concurrency benchmark.");
                return;
            }

            if (alertBanner) alertBanner.classList.add("d-none");
            const b = data.benchmark;
            if (resultsSection) resultsSection.classList.remove("d-none");

            const headline = document.getElementById("sqliteBenchHeadlineAlert");
            if (headline) {
                headline.innerHTML = `<strong>Benchmark Complete (${b.workload.reader_threads} Readers + ${b.workload.writer_threads} Writers):</strong> WAL mode achieved <strong>${b.comparison.throughput_speedup_ratio}x</strong> throughput vs. default rollback journal mode with <strong>${b.wal_mode.lock_errors}</strong> lock errors.`;
            }

            document.getElementById(
                "defaultLockErrorsBadge"
            ).textContent = `${b.default_mode.lock_errors} lock errors`;
            document.getElementById(
                "walLockErrorsBadge"
            ).textContent = `${b.wal_mode.lock_errors} lock errors`;

            document.getElementById("defaultModeMetricsBody").innerHTML = renderModeCard(b.default_mode);
            document.getElementById("walModeMetricsBody").innerHTML = renderModeCard(b.wal_mode);
        });
    }
});