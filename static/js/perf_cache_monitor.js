document.addEventListener("DOMContentLoaded", () => {
    const benchForm = document.getElementById("cacheBenchmarkForm");
    const refreshBtn = document.getElementById("btnRefreshCacheStats");
    const clearBtn = document.getElementById("btnClearDatasetCache");
    const alertBanner = document.getElementById("cacheMonitorAlertBanner");
    const benchSummaryBox = document.getElementById("cacheBenchmarkSummaryBox");
    const benchTableBody = document.getElementById("cacheBenchmarkTableBody");
    const activeEntriesBody = document.getElementById("activeCacheEntriesBody");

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

    function renderStats(stats) {
        if (!stats) return;
        document.getElementById("kpiCacheHitRatio").textContent = `${stats.hit_ratio_pct}%`;
        document.getElementById("kpiCacheHitsMisses").textContent = `${stats.hits} / ${stats.misses}`;
        document.getElementById(
            "kpiCacheOccupancy"
        ).textContent = `${stats.current_entries} / ${stats.max_entries}`;
        document.getElementById(
            "kpiCacheEvictions"
        ).textContent = `${stats.stale_invalidations} / ${stats.evictions}`;

        if (!activeEntriesBody) return;
        const entries = stats.entries || [];
        if (!entries.length) {
            activeEntriesBody.innerHTML =
                '<tr><td colspan="4" class="text-center text-muted py-3">No datasets cached yet.</td></tr>';
            return;
        }

        activeEntriesBody.innerHTML = entries
            .map(
                (ent) => `
        <tr>
          <td class="font-monospace">${escapeHtml(ent.file_name)}</td>
          <td class="font-monospace">${escapeHtml(ent.mtime_ns)}</td>
          <td class="text-end font-monospace">${escapeHtml(ent.cold_parse_ms)}</td>
          <td class="text-end font-monospace">${escapeHtml(ent.hit_count)}</td>
        </tr>`
            )
            .join("");
    }

    if (refreshBtn) {
        refreshBtn.addEventListener("click", async () => {
            const resp = await fetch("/api/perf-cache/stats");
            const data = await resp.json();
            if (resp.ok && data.success) {
                renderStats(data.stats);
            }
        });
    }

    if (clearBtn) {
        clearBtn.addEventListener("click", async () => {
            const resp = await fetch("/api/perf-cache/clear", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    ...(getCsrfToken() ? { "X-CSRFToken": getCsrfToken() } : {}),
                },
                body: JSON.stringify({}),
            });
            const data = await resp.json();
            if (resp.ok && data.success) {
                renderStats(data.stats);
                if (benchSummaryBox) benchSummaryBox.classList.add("d-none");
                showBanner("info", "Cleared LRU dataset cache entries and telemetry counters.");
            }
        });
    }

    if (benchForm) {
        benchForm.addEventListener("submit", async (e) => {
            e.preventDefault();
            const iterInput = document.getElementById("benchmarkIterationsInput");
            const iterations = iterInput ? parseInt(iterInput.value || "50", 10) : 50;

            const resp = await fetch("/api/perf-cache/benchmark", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    ...(getCsrfToken() ? { "X-CSRFToken": getCsrfToken() } : {}),
                },
                body: JSON.stringify({ iterations }),
            });
            const data = await resp.json();

            if (!resp.ok || !data.success) {
                showBanner("danger", data.message || "Could not execute cache benchmark.");
                return;
            }

            if (alertBanner) alertBanner.classList.add("d-none");
            const bench = data.benchmark;
            if (benchSummaryBox) benchSummaryBox.classList.remove("d-none");

            document.getElementById("benchColdAvgMs").textContent = `${bench.aggregate_cold_avg_ms} ms`;
            document.getElementById("benchWarmAvgMs").textContent = `${bench.aggregate_warm_avg_ms} ms`;
            document.getElementById("benchSpeedupFactor").textContent = `${bench.overall_speedup_factor}x`;

            if (benchTableBody) {
                benchTableBody.innerHTML = (bench.files || [])
                    .map(
                        (row) => `
            <tr>
              <td class="font-monospace">${escapeHtml(row.file_name)}</td>
              <td class="text-end font-monospace">${row.size_bytes}</td>
              <td class="text-end font-monospace text-danger">${row.cold_avg_ms}</td>
              <td class="text-end font-monospace text-success">${row.warm_avg_ms}</td>
              <td class="text-end font-monospace fw-bold">${row.speedup_factor}x</td>
            </tr>`
                    )
                    .join("");
            }

            renderStats(bench.cache_stats);
        });
    }
});