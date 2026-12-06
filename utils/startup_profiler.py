import importlib.util
import sys
import time
import tracemalloc
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from flask import Blueprint, Flask


class StartupProfilerError(Exception):
    """Raised when startup cold-boot profiler inputs or budgets fail validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def discover_blueprint_files(blueprints_dir: str | Path = Path("blueprints")) -> List[Path]:
    """
    Discovers all standalone Blueprint modules (`*.py`, excluding `__init__.py`)
    inside `blueprints_dir` in deterministic alphabetical order.
    """
    bp_root = Path(blueprints_dir).resolve()
    if not bp_root.exists() or not bp_root.is_dir():
        raise StartupProfilerError(
            f"Blueprints directory does not exist: '{bp_root}'.",
            status_code=404,
        )

    return sorted(
        fp
        for fp in bp_root.glob("*.py")
        if fp.is_file() and fp.name != "__init__.py" and not fp.name.startswith("_")
    )


def _extract_blueprint_instances(module_obj: Any) -> List[Blueprint]:
    found: List[Blueprint] = []
    seen_ids: set[int] = set()
    for val in vars(module_obj).values():
        if isinstance(val, Blueprint) and id(val) not in seen_ids:
            seen_ids.add(id(val))
            found.append(val)
    return found


def profile_single_blueprint_file(
    bp_file: Path,
    repo_root: Path,
) -> Dict[str, Any]:
    """
    Measures cold-import latency, `tracemalloc` peak memory footprint, and Flask
    `app.register_blueprint()` route registration overhead for a single Blueprint
    module using `importlib.util.spec_from_file_location`.
    """
    resolved_file = bp_file.resolve()
    slug = resolved_file.stem
    ephemeral_mod_name = f"_cold_boot_probe_.{slug}_{time.perf_counter_ns()}"

    # Snapshot `sys.modules` and `sys.path` so each Blueprint is profiled in cold isolation
    baseline_modules = set(sys.modules.keys())
    repo_root_str = str(repo_root.resolve())
    inserted_sys_path = False
    if repo_root_str not in sys.path:
        sys.path.insert(0, repo_root_str)
        inserted_sys_path = True

    started_tracing_here = False
    if not tracemalloc.is_tracing():
        tracemalloc.start()
        started_tracing_here = True

    import_ms = 0.0
    register_ms = 0.0
    peak_mem_kib = 0.0
    net_mem_kib = 0.0
    routes_added = 0
    blueprint_names: List[str] = []
    load_error: Optional[str] = None

    try:
        spec = importlib.util.spec_from_file_location(ephemeral_mod_name, str(resolved_file))
        if spec is None or spec.loader is None:
            raise StartupProfilerError(f"Unable to build ImportSpec for '{resolved_file}'.")

        module_obj = importlib.util.module_from_spec(spec)
        sys.modules[ephemeral_mod_name] = module_obj

        tracemalloc.reset_peak()
        mem_before, _ = tracemalloc.get_traced_memory()
        t_imp_start = time.perf_counter()
        try:
            spec.loader.exec_module(module_obj)
        except Exception as exc:
            load_error = f"{type(exc).__name__}: {exc}"
        import_ms = (time.perf_counter() - t_imp_start) * 1000.0
        mem_after, mem_peak = tracemalloc.get_traced_memory()

        net_mem_kib = max(0.0, (mem_after - mem_before) / 1024.0)
        peak_mem_kib = max(0.0, (mem_peak - mem_before) / 1024.0)

        if load_error is None:
            bp_instances = _extract_blueprint_instances(module_obj)
            blueprint_names = [bp.name for bp in bp_instances]

            probe_app = Flask(f"probe_{slug}")
            rules_before = len(list(probe_app.url_map.iter_rules()))

            t_reg_start = time.perf_counter()
            for bp in bp_instances:
                probe_app.register_blueprint(bp)
            register_ms = (time.perf_counter() - t_reg_start) * 1000.0

            rules_after = len(list(probe_app.url_map.iter_rules()))
            routes_added = max(0, rules_after - rules_before)
    finally:
        # Remove newly imported probe modules so subsequent Blueprint probes remain cold
        for mod_key in list(sys.modules.keys()):
            if mod_key not in baseline_modules:
                sys.modules.pop(mod_key, None)

        if inserted_sys_path and repo_root_str in sys.path:
            sys.path.remove(repo_root_str)

        if started_tracing_here and tracemalloc.is_tracing():
            tracemalloc.stop()

    total_ms = round(import_ms + register_ms, 4)
    return {
        "slug": slug,
        "file_path": resolved_file.relative_to(repo_root.resolve()).as_posix()
        if resolved_file.is_relative_to(repo_root.resolve())
        else str(resolved_file),
        "blueprint_names": blueprint_names,
        "routes_registered": routes_added,
        "import_ms": round(import_ms, 4),
        "register_ms": round(register_ms, 4),
        "total_boot_ms": total_ms,
        "net_memory_kib": round(net_mem_kib, 2),
        "peak_memory_kib": round(peak_mem_kib, 2),
        "status": "OK" if load_error is None else "ERROR",
        "error": load_error,
    }


def profile_blueprint_cold_boot(
    blueprints_dir: str | Path = Path("blueprints"),
    repo_root: Optional[str | Path] = None,
    max_total_boot_ms: float = 2_000.0,
    max_single_import_ms: float = 500.0,
) -> Dict[str, Any]:
    """
    Profiles every Blueprint module under `blueprints_dir` for cold `importlib.util`
    load duration, Flask route registration time, and `tracemalloc` peak heap
    allocation, returning modules sorted descending by `total_boot_ms`.
    """
    bp_root = Path(blueprints_dir).resolve()
    root_dir = Path(repo_root).resolve() if repo_root is not None else bp_root.parent

    if float(max_total_boot_ms) <= 0.0 or float(max_single_import_ms) <= 0.0:
        raise StartupProfilerError(
            "max_total_boot_ms and max_single_import_ms must be positive numbers."
        )

    bp_files = discover_blueprint_files(bp_root)
    if not bp_files:
        raise StartupProfilerError(
            f"No Blueprint *.py files found in '{bp_root}'.",
            status_code=404,
        )

    # Measure baseline Flask core instantiation cost
    t_flask_start = time.perf_counter()
    _ = Flask("baseline_core_probe")
    flask_core_init_ms = round((time.perf_counter() - t_flask_start) * 1000.0, 4)

    module_metrics: List[Dict[str, Any]] = []
    for bp_file in bp_files:
        metrics = profile_single_blueprint_file(bp_file=bp_file, repo_root=root_dir)
        module_metrics.append(metrics)

    # Sort slowest cold-boot bottlenecks first
    module_metrics.sort(key=lambda m: (m["total_boot_ms"], m["peak_memory_kib"]), reverse=True)

    total_import_ms = round(sum(m["import_ms"] for m in module_metrics), 4)
    total_register_ms = round(sum(m["register_ms"] for m in module_metrics), 4)
    cumulative_boot_ms = round(flask_core_init_ms + total_import_ms + total_register_ms, 4)
    total_routes = sum(int(m["routes_registered"]) for m in module_metrics)
    total_net_mem_kib = round(sum(m["net_memory_kib"] for m in module_metrics), 2)
    max_peak_mem_kib = round(max((m["peak_memory_kib"] for m in module_metrics), default=0.0), 2)

    # Attach percentage share of total Blueprint boot time
    denom = max(total_import_ms + total_register_ms, 1e-6)
    for m in module_metrics:
        m["boot_share_pct"] = round((m["total_boot_ms"] / denom) * 100.0, 2)

    violations: List[str] = []
    if cumulative_boot_ms > float(max_total_boot_ms):
        violations.append(
            f"Cumulative cold-boot time {cumulative_boot_ms} ms exceeded budget {max_total_boot_ms} ms."
        )

    for m in module_metrics:
        if m["status"] != "OK":
            violations.append(f"Module '{m['slug']}' failed to import: {m['error']}")
        elif m["import_ms"] > float(max_single_import_ms):
            violations.append(
                f"Module '{m['slug']}' import time {m['import_ms']} ms exceeded budget {max_single_import_ms} ms."
            )

    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "passed": len(violations) == 0,
        "violations": violations,
        "budgets": {
            "max_total_boot_ms": float(max_total_boot_ms),
            "max_single_import_ms": float(max_single_import_ms),
        },
        "summary": {
            "blueprints_profiled": len(module_metrics),
            "total_routes_registered": total_routes,
            "flask_core_init_ms": flask_core_init_ms,
            "total_import_ms": total_import_ms,
            "total_register_ms": total_register_ms,
            "cumulative_cold_boot_ms": cumulative_boot_ms,
            "cumulative_net_memory_kib": total_net_mem_kib,
            "max_module_peak_memory_kib": max_peak_mem_kib,
            "slowest_module": module_metrics[0]["slug"] if module_metrics else None,
        },
        "modules": module_metrics,
    }


def render_startup_bottleneck_markdown(report: Dict[str, Any]) -> str:
    s = report["summary"]
    b = report["budgets"]
    badge = "PASS" if report["passed"] else "FAIL"

    lines: List[str] = [
        f"# Blueprint Cold-Boot & Import Latency Bottleneck Report [{badge}]",
        "",
        f"- **Generated At:** `{report['generated_at_utc']}`",
        f"- **Blueprints Profiled:** `{s['blueprints_profiled']}` modules (`{s['total_routes_registered']}` total URL routes)",
        f"- **Cumulative Cold-Boot Latency:** **{s['cumulative_cold_boot_ms']} ms** (Budget: `<= {b['max_total_boot_ms']} ms`)",
        f"  - Flask Core App Init: `{s['flask_core_init_ms']} ms`",
        f"  - Total `importlib.util` Import Time: `{s['total_import_ms']} ms`",
        f"  - Total `register_blueprint()` Time: `{s['total_register_ms']} ms`",
        f"- **Memory Footprint (`tracemalloc`):** Net `{s['cumulative_net_memory_kib']} KiB` | Max Module Peak `{s['max_module_peak_memory_kib']} KiB`",
        f"- **Top Bottleneck Module:** `{s['slowest_module']}`",
        "",
    ]

    if report["violations"]:
        lines.append("## Startup Budget & Import Violations")
        lines.append("")
        for v in report["violations"]:
            lines.append(f"- {v}")
        lines.append("")

    lines.extend(
        [
            "## Per-Blueprint Cold-Boot Breakdown (Sorted by Total Boot Latency)",
            "",
            "| Rank | Blueprint Module | Routes | Import (`ms`) | Register (`ms`) | Total (`ms`) | Share (%) | Peak Alloc (`KiB`) | Status |",
            "| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
        ]
    )

    for idx, mod in enumerate(report["modules"], start=1):
        lines.append(
            f"| {idx} | `{mod['slug']}` | {mod['routes_registered']} | "
            f"{mod['import_ms']} | {mod['register_ms']} | **{mod['total_boot_ms']}** | "
            f"{mod['boot_share_pct']}% | {mod['peak_memory_kib']} | {mod['status']} |"
        )

    lines.append("")
    return "\n".join(lines)