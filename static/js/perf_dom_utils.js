(function (globalScope) {
    "use strict";

    /**
     * Escapes dynamic text before HTML interpolation to prevent DOM XSS.
     */
    function escapeHtml(val) {
        if (val === null || val === undefined) return "";
        return String(val)
            .replace(/&/g, "&")
            .replace(/</g, "<")
            .replace(/>/g, ">")
            .replace(/"/g, """)
                .replace(/'/g, "'");
    }

    /**
     * Coalesces rapid function invocations into a single trailing call after `delayMs`
     * (defaults to 180ms). Exposes `.cancel()` and `.flush()` helpers.
     */
    function debounce(fn, delayMs = 180) {
        let timerId = null;
        let lastArgs = null;
        let lastThis = null;

        function debounced(...args) {
            lastArgs = args;
            lastThis = this;
            if (timerId !== null) {
                clearTimeout(timerId);
            }
            timerId = setTimeout(() => {
                timerId = null;
                const callArgs = lastArgs;
                const callThis = lastThis;
                lastArgs = null;
                lastThis = null;
                fn.apply(callThis, callArgs);
            }, delayMs);
        }

        debounced.cancel = function cancel() {
            if (timerId !== null) {
                clearTimeout(timerId);
                timerId = null;
            }
            lastArgs = null;
            lastThis = null;
        };

        debounced.flush = function flush() {
            if (timerId !== null) {
                clearTimeout(timerId);
                timerId = null;
                const callArgs = lastArgs;
                const callThis = lastThis;
                lastArgs = null;
                lastThis = null;
                return fn.apply(callThis, callArgs);
            }
            return undefined;
        };

        return debounced;
    }

    /**
     * Combines trailing debounce (180ms default) with `AbortController` in-flight
     * request cancellation so stale HTTP requests never overwrite newer UI state.
     */
    function createCancellableDebouncedFetcher(options = {}) {
        const delayMs = typeof options.delayMs === "number" ? options.delayMs : 180;
        const onAbort = typeof options.onAbort === "function" ? options.onAbort : null;

        let timerId = null;
        let activeController = null;
        let totalIssued = 0;
        let totalAborted = 0;

        function cancelInFlight() {
            if (timerId !== null) {
                clearTimeout(timerId);
                timerId = null;
            }
            if (activeController) {
                activeController.abort();
                activeController = null;
                totalAborted += 1;
                if (onAbort) {
                    onAbort({ totalIssued, totalAborted });
                }
            }
        }

        function request(url, fetchOptions = {}) {
            if (timerId !== null) {
                clearTimeout(timerId);
            }

            return new Promise((resolve, reject) => {
                timerId = setTimeout(async () => {
                    timerId = null;
                    if (activeController) {
                        activeController.abort();
                        totalAborted += 1;
                        if (onAbort) {
                            onAbort({ totalIssued, totalAborted });
                        }
                    }

                    const controller = new AbortController();
                    activeController = controller;
                    totalIssued += 1;

                    try {
                        const response = await fetch(url, {
                            ...fetchOptions,
                            signal: controller.signal,
                        });
                        if (activeController === controller) {
                            activeController = null;
                        }
                        resolve(response);
                    } catch (err) {
                        if (err && err.name === "AbortError") {
                            resolve(null);
                            return;
                        }
                        if (activeController === controller) {
                            activeController = null;
                        }
                        reject(err);
                    }
                }, delayMs);
            });
        }

        function getMetrics() {
            return { totalIssued, totalAborted };
        }

        return {
            request,
            cancelInFlight,
            getMetrics,
        };
    }

    /**
     * Batches multiple DOM write callbacks within a single `requestAnimationFrame`
     * tick to avoid layout thrashing across high-frequency UI updates.
     */
    function createRafBatchScheduler() {
        let rafId = null;
        const pendingTasks = new Map();
        let batchesFlushed = 0;

        const scheduleFrame =
            typeof globalScope.requestAnimationFrame === "function"
                ? globalScope.requestAnimationFrame.bind(globalScope)
                : (cb) => setTimeout(cb, 16);

        const cancelFrame =
            typeof globalScope.cancelAnimationFrame === "function"
                ? globalScope.cancelAnimationFrame.bind(globalScope)
                : clearTimeout;

        function flushNow() {
            if (rafId !== null) {
                cancelFrame(rafId);
                rafId = null;
            }
            if (pendingTasks.size === 0) return;

            const tasks = Array.from(pendingTasks.values());
            pendingTasks.clear();
            batchesFlushed += 1;

            for (let i = 0; i < tasks.length; i += 1) {
                tasks[i]();
            }
        }

        function schedule(key, taskFn) {
            if (typeof taskFn !== "function") return;
            pendingTasks.set(String(key), taskFn);
            if (rafId === null) {
                rafId = scheduleFrame(() => {
                    rafId = null;
                    flushNow();
                });
            }
        }

        function getBatchesFlushed() {
            return batchesFlushed;
        }

        return {
            schedule,
            flushNow,
            getBatchesFlushed,
        };
    }

    /**
     * Windowed (virtualized) list renderer that mounts only the visible slice of
     * rows plus a small overscan buffer inside a fixed-height scroll viewport,
     * keeping DOM node count constant O(viewport / rowHeight) even for 10,000+ rows.
     */
    function createWindowedListRenderer(config) {
        const viewportEl = config.viewportEl;
        const rowHeight = Math.max(24, Number(config.rowHeight) || 44);
        const overscan = Math.max(1, Number(config.overscan) || 4);
        const renderRowHtml = config.renderRowHtml;
        const onRenderStats = typeof config.onRenderStats === "function" ? config.onRenderStats : null;

        if (!viewportEl || typeof renderRowHtml !== "function") {
            throw new Error("createWindowedListRenderer requires `viewportEl` and `renderRowHtml`.");
        }

        let items = Array.isArray(config.items) ? config.items : [];
        const rafScheduler = createRafBatchScheduler();

        viewportEl.style.position = "relative";
        viewportEl.style.overflowY = "auto";

        const spacerEl = document.createElement("div");
        spacerEl.style.position = "relative";
        spacerEl.style.width = "100%";

        const sliceHostEl = document.createElement("div");
        sliceHostEl.style.position = "absolute";
        sliceHostEl.style.left = "0";
        sliceHostEl.style.right = "0";
        sliceHostEl.style.top = "0";

        spacerEl.appendChild(sliceHostEl);
        viewportEl.innerHTML = "";
        viewportEl.appendChild(spacerEl);

        function renderVisibleSlice() {
            const totalCount = items.length;
            const totalHeightPx = totalCount * rowHeight;
            spacerEl.style.height = `${totalHeightPx}px`;

            if (totalCount === 0) {
                sliceHostEl.style.transform = "translateY(0px)";
                sliceHostEl.innerHTML =
                    '<div class="text-center text-muted py-4 small">No matching placement records found.</div>';
                if (onRenderStats) {
                    onRenderStats({
                        totalItems: 0,
                        renderedNodes: 0,
                        startIndex: 0,
                        endIndex: 0,
                        rafBatches: rafScheduler.getBatchesFlushed(),
                    });
                }
                return;
            }

            const scrollTop = viewportEl.scrollTop || 0;
            const viewportHeight = viewportEl.clientHeight || 420;

            const rawStart = Math.floor(scrollTop / rowHeight) - overscan;
            const startIndex = Math.max(0, rawStart);
            const visibleCapacity = Math.ceil(viewportHeight / rowHeight) + overscan * 2;
            const endIndex = Math.min(totalCount, startIndex + visibleCapacity);

            const offsetY = startIndex * rowHeight;
            sliceHostEl.style.transform = `translateY(${offsetY}px)`;

            const htmlParts = [];
            for (let idx = startIndex; idx < endIndex; idx += 1) {
                htmlParts.push(renderRowHtml(items[idx], idx, rowHeight));
            }
            sliceHostEl.innerHTML = htmlParts.join("");

            if (onRenderStats) {
                onRenderStats({
                    totalItems: totalCount,
                    renderedNodes: endIndex - startIndex,
                    startIndex,
                    endIndex,
                    rafBatches: rafScheduler.getBatchesFlushed(),
                });
            }
        }

        function scheduleRender() {
            rafScheduler.schedule("windowed-slice", renderVisibleSlice);
        }

        function setItems(nextItems) {
            items = Array.isArray(nextItems) ? nextItems : [];
            viewportEl.scrollTop = 0;
            scheduleRender();
        }

        function destroy() {
            viewportEl.removeEventListener("scroll", scheduleRender);
        }

        viewportEl.addEventListener("scroll", scheduleRender, { passive: true });
        scheduleRender();

        return {
            setItems,
            scheduleRender,
            flushNow: () => rafScheduler.flushNow(),
            destroy,
        };
    }

    const PerfDomUtils = {
        escapeHtml,
        debounce,
        createCancellableDebouncedFetcher,
        createRafBatchScheduler,
        createWindowedListRenderer,
    };

    globalScope.PerfDomUtils = PerfDomUtils;
    if (typeof module !== "undefined" && module.exports) {
        module.exports = PerfDomUtils;
    }
})(typeof window !== "undefined" ? window : globalThis);