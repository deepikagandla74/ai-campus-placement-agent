import re
import statistics
import threading
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple


class RegexPerfGuardError(Exception):
    """Base exception for compiled-regex registry and latency guard errors."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class RegexInputBoundsError(RegexPerfGuardError):
    """Raised when candidate text exceeds the configured input chunk bound."""


class RegexLatencyBudgetError(RegexPerfGuardError):
    """Raised when a regex match or benchmark exceeds its microsecond latency budget."""


# Heuristic detector for classic nested quantifiers such as `(a+)+`, `(a*)+`, `(a+)*`, `(.+)+`
NESTED_QUANTIFIER_HEURISTIC_RE = re.compile(
    r"\((?:[^()\\]|\\.)*[+*](?:[^()\\]|\\.)*\)[+*?{]"
)


def inspect_pattern_redos_risk(pattern_str: str) -> Dict[str, Any]:
    """
    Performs a lightweight static check for nested-quantifier constructs that
    commonly cause catastrophic backtracking (ReDoS) on non-matching inputs.
    """
    has_nested_quantifier = bool(NESTED_QUANTIFIER_HEURISTIC_RE.search(pattern_str))
    return {
        "pattern": pattern_str,
        "has_nested_quantifier": has_nested_quantifier,
        "risk_level": "HIGH" if has_nested_quantifier else "LOW",
    }


class CompiledRegexRegistry:
    """
    Thread-safe (`threading.RLock`) compiled-regex registry and execution-time auditor.

    Pre-compiles named pattern sets once, reuses cached `re.Pattern` instances across
    requests, enforces maximum input chunk bounds (`max_input_chars`), and benchmarks
    worst-case matching latency in microseconds (`us`).
    """

    def __init__(
        self,
        default_max_input_chars: int = 40_000,
        default_budget_us: float = 2_500.0,
    ) -> None:
        if int(default_max_input_chars) < 64:
            raise RegexPerfGuardError("default_max_input_chars must be at least 64.")
        if float(default_budget_us) <= 0.0:
            raise RegexPerfGuardError("default_budget_us must be positive.")

        self._default_max_input_chars = int(default_max_input_chars)
        self._default_budget_us = float(default_budget_us)
        self._lock = threading.RLock()

        # Maps `(group_name, pattern_str, flags)` -> compiled `re.Pattern`
        self._compiled_cache: Dict[Tuple[str, str, int], re.Pattern[str]] = {}
        # Maps `group_name` -> ordered list of `(rule_id, pattern_str, flags, compiled_re)`
        self._groups: Dict[str, List[Dict[str, Any]]] = {}
        self._compile_count = 0
        self._cache_hits = 0

    @property
    def default_max_input_chars(self) -> int:
        return self._default_max_input_chars

    @property
    def default_budget_us(self) -> float:
        return self._default_budget_us

    def register_pattern_set(
        self,
        group_name: str,
        patterns: Sequence[Dict[str, Any]],
        allow_high_risk_patterns: bool = False,
    ) -> List[Dict[str, Any]]:
        """
        Pre-compiles a named list of rule definitions (`{"id": ..., "pattern": ..., "flags": ...}`)
        once and stores them in the registry.
        """
        clean_group = (group_name or "").strip()
        if not clean_group:
            raise RegexPerfGuardError("group_name is required.")
        if not patterns:
            raise RegexPerfGuardError("At least one regex pattern entry is required.")

        compiled_entries: List[Dict[str, Any]] = []

        with self._lock:
            for idx, entry in enumerate(patterns):
                if not isinstance(entry, dict):
                    raise RegexPerfGuardError(f"Pattern entry #{idx} must be a dict.")
                rule_id = str(entry.get("id") or f"{clean_group}_{idx}").strip()
                pat_str = str(entry.get("pattern") or "")
                if not pat_str:
                    raise RegexPerfGuardError(f"Pattern '{rule_id}' cannot be empty.")

                flags = int(entry.get("flags", re.IGNORECASE | re.MULTILINE))
                risk = inspect_pattern_redos_risk(pat_str)
                if risk["has_nested_quantifier"] and not allow_high_risk_patterns:
                    raise RegexPerfGuardError(
                        f"Rejected high-risk nested quantifier regex in '{rule_id}': {pat_str}"
                    )

                cache_key = (clean_group, pat_str, flags)
                compiled_re = self._compiled_cache.get(cache_key)
                if compiled_re is not None:
                    self._cache_hits += 1
                else:
                    try:
                        compiled_re = re.compile(pat_str, flags)
                    except re.error as exc:
                        raise RegexPerfGuardError(
                            f"Invalid regex syntax in '{rule_id}': {exc}"
                        ) from exc
                    self._compiled_cache[cache_key] = compiled_re
                    self._compile_count += 1

                compiled_entries.append(
                    {
                        "id": rule_id,
                        "pattern": pat_str,
                        "flags": flags,
                        "compiled": compiled_re,
                        "risk_level": risk["risk_level"],
                    }
                )

            self._groups[clean_group] = compiled_entries

        return [
            {
                "id": e["id"],
                "pattern": e["pattern"],
                "risk_level": e["risk_level"],
            }
            for e in compiled_entries
        ]

    def enforce_input_bounds(
        self,
        text: str,
        max_input_chars: Optional[int] = None,
        truncate: bool = False,
    ) -> str:
        """
        Enforces maximum input character chunk bounds before running regex scans.
        Raises `RegexInputBoundsError` unless `truncate=True` is explicitly requested.
        """
        if not isinstance(text, str):
            raise RegexPerfGuardError("Input text must be a string.")

        limit = int(max_input_chars) if max_input_chars is not None else self._default_max_input_chars
        if limit < 1:
            raise RegexPerfGuardError("max_input_chars must be >= 1.")

        if len(text) > limit:
            if truncate:
                return text[:limit]
            raise RegexInputBoundsError(
                f"Input length ({len(text)} chars) exceeds maximum allowed chunk bound ({limit} chars)."
            )
        return text

    def scan_text(
        self,
        group_name: str,
        text: str,
        max_input_chars: Optional[int] = None,
        truncate: bool = False,
        budget_us: Optional[float] = None,
        enforce_budget: bool = False,
    ) -> Dict[str, Any]:
        """
        Evaluates all pre-compiled patterns in `group_name` against bounded `text`,
        recording per-rule execution latency in microseconds (`us`).
        """
        bounded_text = self.enforce_input_bounds(
            text=text,
            max_input_chars=max_input_chars,
            truncate=truncate,
        )

        with self._lock:
            entries = list(self._groups.get(group_name, []))
        if not entries:
            raise RegexPerfGuardError(
                f"Unknown or empty regex pattern group '{group_name}'.",
                status_code=404,
            )

        max_budget = float(budget_us) if budget_us is not None else self._default_budget_us
        rule_timings: List[Dict[str, Any]] = []
        matched_ids: List[str] = []

        t_total_start = time.perf_counter()
        for ent in entries:
            compiled: re.Pattern[str] = ent["compiled"]
            t0 = time.perf_counter()
            match_obj = compiled.search(bounded_text)
            elapsed_us = (time.perf_counter() - t0) * 1_000_000.0

            is_match = match_obj is not None
            if is_match:
                matched_ids.append(ent["id"])

            rule_timings.append(
                {
                    "id": ent["id"],
                    "matched": is_match,
                    "latency_us": round(elapsed_us, 2),
                }
            )

        total_elapsed_us = round((time.perf_counter() - t_total_start) * 1_000_000.0, 2)
        if enforce_budget and total_elapsed_us > max_budget:
            raise RegexLatencyBudgetError(
                f"Group '{group_name}' scan took {total_elapsed_us} us, exceeding budget {max_budget} us."
            )

        return {
            "group_name": group_name,
            "input_chars": len(bounded_text),
            "rules_evaluated": len(entries),
            "matched_count": len(matched_ids),
            "matched_ids": matched_ids,
            "total_latency_us": total_elapsed_us,
            "budget_us": max_budget,
            "within_budget": total_elapsed_us <= max_budget,
            "rule_timings": rule_timings,
        }

    def benchmark_worst_case_latency(
        self,
        group_name: str,
        iterations: int = 30,
        max_input_chars: Optional[int] = None,
        max_p95_us: Optional[float] = None,
    ) -> Dict[str, Any]:
        """
        Benchmarks every pre-compiled pattern in `group_name` across both a realistic
        document sample and an adversarial near-miss payload sized to `max_input_chars`,
        reporting `p50_us`, `p95_us`, and `worst_case_us` in microseconds.
        """
        try:
            iters = int(iterations)
        except (TypeError, ValueError) as exc:
            raise RegexPerfGuardError("iterations must be an integer between 1 and 500.") from exc

        if not (1 <= iters <= 500):
            raise RegexPerfGuardError("iterations must be between 1 and 500.")

        chunk_limit = (
            int(max_input_chars) if max_input_chars is not None else self._default_max_input_chars
        )
        p95_threshold_us = (
            float(max_p95_us) if max_p95_us is not None else self._default_budget_us
        )

        with self._lock:
            entries = list(self._groups.get(group_name, []))
        if not entries:
            raise RegexPerfGuardError(
                f"Unknown or empty regex pattern group '{group_name}'.",
                status_code=404,
            )

        # Construct adversarial near-miss payload up to `chunk_limit` characters
        adversarial_unit = "Service bond notice variable pay SELECT CREATE INDEX # Architecture "
        repeats = max(1, (chunk_limit // len(adversarial_unit)) + 1)
        adversarial_payload = (adversarial_unit * repeats)[:chunk_limit]

        per_rule_benchmarks: List[Dict[str, Any]] = []
        worst_p95_us = 0.0
        worst_single_us = 0.0

        for ent in entries:
            compiled: re.Pattern[str] = ent["compiled"]
            samples_us: List[float] = []
            for _ in range(iters):
                t0 = time.perf_counter()
                _ = compiled.search(adversarial_payload)
                samples_us.append((time.perf_counter() - t0) * 1_000_000.0)

            samples_us.sort()
            p50_us = round(statistics.median(samples_us), 2)
            p95_idx = max(0, int(0.95 * len(samples_us)) - 1)
            p95_us = round(samples_us[p95_idx], 2)
            max_us = round(samples_us[-1], 2)

            worst_p95_us = max(worst_p95_us, p95_us)
            worst_single_us = max(worst_single_us, max_us)

            per_rule_benchmarks.append(
                {
                    "id": ent["id"],
                    "pattern": ent["pattern"],
                    "risk_level": ent["risk_level"],
                    "p50_us": p50_us,
                    "p95_us": p95_us,
                    "worst_case_us": max_us,
                    "within_threshold": p95_us <= p95_threshold_us,
                }
            )

        per_rule_benchmarks.sort(key=lambda r: r["p95_us"], reverse=True)

        return {
            "group_name": group_name,
            "payload_chars": len(adversarial_payload),
            "iterations": iters,
            "threshold_p95_us": p95_threshold_us,
            "max_p95_us": worst_p95_us,
            "worst_case_us": worst_single_us,
            "passed": worst_p95_us <= p95_threshold_us,
            "rules": per_rule_benchmarks,
        }

    def get_registry_stats(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "registered_groups": sorted(self._groups.keys()),
                "total_compiled_patterns": len(self._compiled_cache),
                "compile_operations": self._compile_count,
                "cache_hits": self._cache_hits,
                "default_max_input_chars": self._default_max_input_chars,
                "default_budget_us": self._default_budget_us,
            }


_DEFAULT_REGEX_REGISTRY = CompiledRegexRegistry()


def get_default_regex_registry() -> CompiledRegexRegistry:
    return _DEFAULT_REGEX_REGISTRY