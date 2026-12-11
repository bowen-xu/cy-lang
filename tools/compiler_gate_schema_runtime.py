"""Load command summaries and enforce their stable schemas."""

from __future__ import annotations

import importlib
import json
import math
import statistics
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, TypeGuard, cast

from tools.json_contracts import object_map

__all__: list[str] = [
    "GateCommandResult",
    "build_exception_audit_command",
    "build_fibonacci_command",
    "failing_strict_true_checks",
    "is_positive_finite_number",
    "object_map",
    "summary_schema_error",
    "validate_fibonacci_ir_guard",
    "validate_fibonacci_o0_inline_body_guard",
    "validate_fibonacci_timing_section",
]


_COMPILER_GATE_SCHEMA_VALIDATORS: dict[str, tuple[str, ...]] = {
    "exception_abi": ("exception_abi",),
    "fibonacci": ("fibonacci",),
    "primitive_support": ("primitive_support",),
    "destructor_policy": ("destructor_policy",),
    "external_lifecycle": (
        "external_lifecycle_01",
        "external_lifecycle_02",
        "external_lifecycle_03",
        "external_lifecycle_04",
        "external_lifecycle_final",
    ),
    "callable_storage_abi": ("callable_storage_abi",),
}


def _run_compiler_gate_schema_validator(
    name: str,
    summary: dict[str, object],
) -> str | None:
    """Validate one independently reviewable summary-schema section."""

    module = cast(
        _SchemaValidator,
        cast(object, importlib.import_module(f"tools.compiler_gate_schema.{name}")),
    )
    return module.validate(summary)


class _SchemaValidator(Protocol):
    """Explicit validator contract for a single gate schema module."""

    def validate(self, summary: dict[str, object]) -> str | None:
        """Validate a gate summary section."""

        ...


@dataclass
class GateCommandResult:
    """Store one compiler gate command result and its validated summary."""

    name: str
    command: list[str]
    returncode: int
    stdout: str
    stderr: str
    summary: dict[str, object] | None
    error: str | None = None

    @property
    def passed(self) -> bool:
        """Return whether the command and its summary schema both passed."""

        return (
            self.returncode == 0 and self.error is None and _summary_passed(self.name, self.summary)
        )


def _failing_bool_checks(checks: dict[str, object]) -> list[str]:
    return sorted(
        name for name, value in checks.items() if isinstance(value, bool) and value is not True
    )


def failing_strict_true_checks(checks: dict[str, object]) -> list[str]:
    """Return check names whose values are not strictly True."""
    return sorted(name for name, value in checks.items() if value is not True)


def summary_schema_error(name: str, summary: dict[str, object] | None) -> str | None:
    """Return validation errors for the gate summary schema."""
    if summary is None:
        return f"{name} summary JSON was not loaded"
    validators = _COMPILER_GATE_SCHEMA_VALIDATORS.get(name)
    if validators is not None:
        for validator in validators:
            error = _run_compiler_gate_schema_validator(validator, summary)
            if error is not None:
                return error
        return None
    if not isinstance(summary.get("passed"), bool):
        return f"{name} summary JSON is missing boolean field: passed"
    return None


def is_positive_finite_number(value: object) -> TypeGuard[int | float]:
    """Return whether a value is a positive finite number."""
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        and value > 0
    )


def validate_fibonacci_timing_section(value: object, path: str) -> str | None:
    """Validate the summary structure of the Fibonacci timing section."""
    if not isinstance(value, dict):
        return f"fibonacci summary JSON is missing object field: {path}"
    value_map = object_map(cast(object, value))
    opt = value_map.get("opt")
    if not isinstance(opt, str) or not opt:
        return f"fibonacci summary JSON is missing optimization label: {path}.opt"
    samples = value_map.get("samples")
    if not isinstance(samples, list) or not samples:
        return f"fibonacci summary JSON must report non-empty timing samples: {path}.samples"
    sample_values = cast(list[object], samples)
    numeric_samples = [sample for sample in sample_values if is_positive_finite_number(sample)]
    if len(numeric_samples) != len(sample_values):
        return (
            f"fibonacci summary JSON timing samples must be positive finite numbers: {path}.samples"
        )
    best_seconds = value_map.get("best_seconds")
    if not is_positive_finite_number(best_seconds):
        return (
            f"fibonacci summary JSON must report positive finite best_seconds: {path}.best_seconds"
        )
    median_seconds = value_map.get("median_seconds")
    if not is_positive_finite_number(median_seconds):
        return (
            f"fibonacci summary JSON must report positive finite "
            f"median_seconds: {path}.median_seconds"
        )
    if not math.isclose(
        float(best_seconds),
        min(float(sample) for sample in numeric_samples),
        rel_tol=1e-9,
        abs_tol=1e-12,
    ):
        return f"fibonacci summary JSON best_seconds does not match samples: {path}.best_seconds"
    expected_median = statistics.median(float(sample) for sample in numeric_samples)
    if not math.isclose(float(median_seconds), expected_median, rel_tol=1e-9, abs_tol=1e-12):
        return (
            f"fibonacci summary JSON median_seconds does not match samples: {path}.median_seconds"
        )
    if float(median_seconds) < float(best_seconds):
        return (
            f"fibonacci summary JSON median_seconds is less "
            f"than best_seconds: {path}.median_seconds"
        )
    return None


def validate_fibonacci_ir_guard(value: object, path: str) -> str | None:
    """Validate the summary structure of the Fibonacci LLVM IR guard."""
    if not isinstance(value, dict):
        return f"fibonacci summary JSON is missing object field: {path}"
    value_map = object_map(cast(object, value))
    opt = value_map.get("opt")
    if not isinstance(opt, str) or not opt:
        return f"fibonacci IR guard is missing optimization label: {path}.opt"
    if value_map.get("skipped") is not False:
        return f"fibonacci IR guard must run and must not be skipped: {path}"
    if value_map.get("passed") is not True:
        return f"fibonacci IR guard did not pass: {path}"
    checks_value = value_map.get("checks")
    checks = object_map(cast(object, checks_value)) if isinstance(checks_value, dict) else None
    if not isinstance(checks, dict):
        return f"fibonacci summary JSON is missing object field: {path}.checks"
    if checks.get("hot_path") is not True:
        return f"fibonacci hot-path IR check did not pass: {path}"
    hot_path_value = checks.get("hot_path_checks")
    hot_path_checks = (
        object_map(cast(object, hot_path_value)) if isinstance(hot_path_value, dict) else None
    )
    if not isinstance(hot_path_checks, dict):
        return f"fibonacci summary JSON is missing object field: {path}.checks.hot_path_checks"
    for field in (
        "has_clean_signature",
        "has_no_explicit_exception_state_traffic",
        "has_no_invoke",
        "has_no_throw_object_construction",
        "has_no_inline_primitive_residuals",
        "has_unsigned_base_case",
        "has_no_signed_loop_base_case",
        "has_plain_recursive_call",
    ):
        if hot_path_checks.get(field) is not True:
            return f"fibonacci hot-path IR detailed check did not pass: {path}.{field}"
    residual_value = hot_path_checks.get("inline_primitive_residual_symbols")
    residual_symbols = (
        cast(list[object], residual_value) if isinstance(residual_value, list) else None
    )
    if not isinstance(residual_symbols, list) or not all(
        isinstance(symbol, str) for symbol in residual_symbols
    ):
        return f"fibonacci hot-path IR detailed check must report residual symbols: {path}"
    if residual_symbols:
        return (
            f"fibonacci hot-path IR detailed check reports inline primitive residual "
            f"symbols: {path}"
        )
    violations_value = hot_path_checks.get("violations")
    violations = (
        cast(list[object], violations_value) if isinstance(violations_value, list) else None
    )
    if not isinstance(violations, list) or not all(
        isinstance(violation, str) for violation in violations
    ):
        return f"fibonacci hot-path IR detailed check must report violations: {path}"
    if violations:
        return f"fibonacci hot-path IR detailed check reports violations: {path}"
    if checks.get("inline_primitive_module") is not True:
        return f"fibonacci inline primitive module residual check did not pass: {path}"
    symbol_count = checks.get("inline_primitive_symbol_count")
    if not isinstance(symbol_count, int) or symbol_count <= 0:
        return (
            f"fibonacci inline primitive module residual check must report a positive "
            f"symbol count: {path}"
        )
    dynamic_check_failures = _failing_bool_checks(checks)
    if dynamic_check_failures:
        return f"fibonacci IR guard dynamic check did not pass: {path}." + ", ".join(
            dynamic_check_failures
        )
    dynamic_hot_path_failures = _failing_bool_checks(hot_path_checks)
    if dynamic_hot_path_failures:
        return f"fibonacci hot-path IR dynamic check did not pass: {path}." + ", ".join(
            dynamic_hot_path_failures
        )
    return None


def validate_fibonacci_o0_inline_body_guard(value: object, path: str) -> str | None:
    """Validate the summary structure of the Fibonacci O0 inline body guard."""
    if not isinstance(value, dict):
        return f"fibonacci summary JSON is missing object field: {path}"
    value_map = object_map(cast(object, value))
    if value_map.get("skipped") is not False:
        return f"fibonacci O0 inline body guard must run and must not be skipped: {path}"
    if value_map.get("passed") is not True:
        return f"fibonacci O0 inline body guard did not pass: {path}"
    checks_value = value_map.get("checks")
    checks = object_map(cast(object, checks_value)) if isinstance(checks_value, dict) else None
    if not isinstance(checks, dict):
        return f"fibonacci summary JSON is missing object field: {path}.checks"
    if checks.get("inline_body_module") is not True:
        return f"fibonacci O0 inline body module check did not pass: {path}"
    if checks.get("used_inline_primitive_no_invoke") is not True:
        return f"fibonacci O0 inline primitive calls must report no invoke edges: {path}"
    if checks.get("used_inline_primitive_required_attrs") is not True:
        return f"fibonacci O0 inline primitive definitions must report required attrs: {path}"
    registry_count = checks.get("inline_primitive_symbol_count")
    if not isinstance(registry_count, int) or registry_count <= 0:
        return (
            f"fibonacci O0 inline body guard must report a positive registry symbol count: {path}"
        )
    used_count = checks.get("used_inline_primitive_symbol_count")
    if not isinstance(used_count, int) or used_count <= 0:
        return f"fibonacci O0 inline body guard must report a positive used symbol count: {path}"
    if used_count > registry_count:
        return (
            f"fibonacci O0 inline body guard used symbol count exceeds registry symbol "
            f"count: {path}"
        )
    used_symbols_value = checks.get("used_inline_primitive_symbols")
    used_symbols = (
        cast(list[object], used_symbols_value) if isinstance(used_symbols_value, list) else None
    )
    if not isinstance(used_symbols, list) or not all(
        isinstance(symbol, str) for symbol in used_symbols
    ):
        return f"fibonacci O0 inline body guard must report used symbol names: {path}"
    if len(used_symbols) != used_count:
        return f"fibonacci O0 inline body guard used symbol count does not match names: {path}"
    symbol_names = [cast(str, symbol) for symbol in used_symbols]
    if symbol_names != sorted(set(symbol_names)):
        return f"fibonacci O0 inline body guard used symbol names must be sorted and unique: {path}"
    dynamic_check_failures = _failing_bool_checks(checks)
    if dynamic_check_failures:
        return f"fibonacci O0 inline body dynamic check did not pass: {path}." + ", ".join(
            dynamic_check_failures
        )
    return None


def _summary_passed(name: str, summary: dict[str, object] | None) -> bool:
    if summary_schema_error(name, summary) is not None or summary is None:
        return False
    if name == "fibonacci":
        ratio_value = summary.get("ratio")
        ratio = object_map(cast(object, ratio_value)) if isinstance(ratio_value, dict) else None
        return isinstance(ratio, dict) and bool(ratio.get("passed"))
    return bool(summary["passed"])


def _read_summary(path: Path) -> tuple[dict[str, object] | None, str | None]:
    try:
        return json.loads(path.read_text(encoding="utf-8")), None
    except FileNotFoundError:
        return None, f"summary JSON was not written: {path}"
    except json.JSONDecodeError as exc:
        return None, f"summary JSON is invalid: {path}: {exc}"


def _run_command(  # pyright: ignore[reportUnusedFunction] Re-exported for compatibility by compiler_runtime_optimization_gate
    name: str, command: list[str], summary_path: Path, *, cwd: Path
) -> GateCommandResult:
    result = subprocess.run(
        command,
        cwd=cwd,
        text=True,
        capture_output=True,
        check=False,
    )
    summary, error = _read_summary(summary_path)
    if error is None:
        error = summary_schema_error(name, summary)
    return GateCommandResult(
        name=name,
        command=command,
        returncode=result.returncode,
        stdout=result.stdout,
        stderr=result.stderr,
        summary=summary,
        error=error,
    )


def build_exception_audit_command(
    *, root: Path, summary_path: Path, cy_globs: list[str]
) -> list[str]:
    """Build the exception ABI residual audit command line."""

    command = [
        sys.executable,
        str(root / "tools" / "audit_exception_abi_residuals.py"),
    ]
    for pattern in cy_globs:
        command.extend(["--cy-glob", pattern])
    command.extend(
        [
            "--keep-going",
            "--summary-only",
            "--enforce-source-budget",
            "--summary-json",
            str(summary_path),
        ]
    )
    return command


def build_fibonacci_command(
    *,
    root: Path,
    summary_path: Path,
    runs: int,
    cy_opt: str,
    ir_guard_opt: str,
    extra_ir_guard_opts: list[str],
    max_ratio: float | None,
    cpp_exe: Path | None = None,
) -> list[str]:
    """Build the Fibonacci performance and IR guard command line."""

    command = [
        sys.executable,
        str(root / "tools" / "compare_fibonacci_perf.py"),
        "--runs",
        str(runs),
        f"--cy-opt={cy_opt}",
        f"--ir-guard-opt={ir_guard_opt}",
        "--summary-json",
        str(summary_path),
    ]
    for opt in extra_ir_guard_opts:
        command.append(f"--extra-ir-guard-opt={opt}")
    if max_ratio is not None:
        command.extend(["--max-ratio", str(max_ratio)])
    if cpp_exe is not None:
        command.extend(["--cpp-exe", str(cpp_exe)])
    return command
