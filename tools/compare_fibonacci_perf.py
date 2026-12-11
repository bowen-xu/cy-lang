"""Compare reported fibonacci benchmark times for Cy and C++."""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Protocol, cast

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cyc.optimization import (
    assert_no_inline_primitive_calls,
    llvm_global_name_reference_pattern,
    matched_llvm_global_name,
)
from cyc.support_runtime_policy import inline_primitive_symbols

__all__: list[str] = [
    "DIRECT_FIBONACCI_CALL_RE",
    "FIBONACCI_SIGNED_LOOP_BASE_CASE_RE",
    "FIBONACCI_UNSIGNED_BASE_CASE_RE",
    "FUNCTION_HEADER_RE",
    "INDIRECT_CALL_RE",
    "LLVM_CALL_REF_RE",
    "LLVM_DECLARE_REF_RE",
    "LLVM_DEFINE_REF_RE",
    "ROOT",
    "TIME_RE",
    "assert_clean_fibonacci_hot_path",
    "assert_clean_fibonacci_ir_module",
    "assert_direct_native_fibonacci_assembly",
    "assert_direct_native_fibonacci_call",
    "assert_no_inline_primitive_calls",
    "build_performance_summary",
    "extract_assembly_function",
    "extract_ir_function",
    "fibonacci_base_case_shape_violations",
    "fibonacci_hot_path_check_summary",
    "fibonacci_hot_path_violations",
    "fibonacci_ir_guard_summary",
    "inline_primitive_o0_body_summary",
    "inline_primitive_reference_pattern",
    "inline_primitive_residual_symbols",
    "inline_primitive_symbols",
    "llvm_global_name_reference_pattern",
    "main",
    "matched_llvm_global_name",
    "ratio_limit_violation",
    "resolve_cpp_baseline_exe",
    "run_fibonacci_guards",
]

TIME_RE = re.compile(r"(?:执行时间|execution time:)\s+([0-9.]+)\s*(?:秒|seconds)")
FUNCTION_HEADER_RE = re.compile(r"^define\b.*@\"?([A-Za-z_][A-Za-z0-9_]*)\"?\(", re.MULTILINE)
DIRECT_FIBONACCI_CALL_RE = re.compile(r"\b(?:bl|callq?|jmpq?)\s+_?fibonacci\b")
INDIRECT_CALL_RE = re.compile(r"\b(?:blr|br\s+x[0-9]+|callq?\s+\*|jmpq?\s+\*)")
FIBONACCI_UNSIGNED_BASE_CASE_RE = re.compile(r"\bicmp\s+(?:samesign\s+)?ult\s+i64\b[^\n]*,\s*2\b")
FIBONACCI_SIGNED_LOOP_BASE_CASE_RE = re.compile(r"\bicmp\s+slt\s+i64\s+%n\.tr[^\n]*,\s*2\b")
LLVM_CALL_REF_RE = re.compile(
    r'\b(?:call|invoke)\b[^@\n]*@(?:"([^"\\]*(?:\\.[^"\\]*)*)"|([A-Za-z_$.-][A-Za-z0-9_$.-]*))'
)
LLVM_DEFINE_REF_RE = re.compile(
    r'\bdefine\b([^\n]*)@(?:"([^"\\]*(?:\\.[^"\\]*)*)"|([A-Za-z_$.-][A-Za-z0-9_$.-]*))'
)
LLVM_DECLARE_REF_RE = re.compile(
    r'\bdeclare\b[^\n]*@(?:"([^"\\]*(?:\\.[^"\\]*)*)"|([A-Za-z_$.-][A-Za-z0-9_$.-]*))'
)


def _run(cmd: list[str]) -> str:
    result = subprocess.run(cmd, cwd=ROOT, text=True, capture_output=True, check=True)
    return result.stdout


def _run_quiet(cmd: list[str]) -> None:
    _ = subprocess.run(cmd, cwd=ROOT, text=True, capture_output=True, check=True)


def _reported_time(output: str) -> float:
    match = TIME_RE.search(output)
    if not match:
        raise RuntimeError(f"Could not parse reported time from output:\n{output}")
    return float(match.group(1))


def _samples(cmd: list[str], runs: int) -> list[float]:
    return [_reported_time(_run(cmd)) for _ in range(runs)]


def resolve_cpp_baseline_exe(cpp_exe: Path | None) -> Path:
    """Resolve and validate the configured C++ Fibonacci baseline executable."""

    env_path = os.environ.get("CY_FIBONACCI_CPP_EXE")
    selected = cpp_exe or (Path(env_path) if env_path else ROOT / "fibonacci_cpp")
    if not selected.is_absolute():
        selected = ROOT / selected
    if not selected.is_file():
        raise FileNotFoundError(
            f"C++ fibonacci baseline executable not found: {selected}. "
            + "Build it outside this benchmark script and pass "
            + "--cpp-exe, or set CY_FIBONACCI_CPP_EXE."
        )
    return selected


def ratio_limit_violation(ratio: float, max_ratio: float | None) -> str | None:
    """Return a diagnostic when a measured Cy/C++ ratio exceeds its limit."""

    if max_ratio is None:
        return None
    if max_ratio <= 0:
        raise ValueError("--max-ratio must be positive")
    if ratio > max_ratio:
        return f"Cy/C++ best ratio {ratio:.3f}x exceeds max allowed {max_ratio:.3f}x"
    return None


def build_performance_summary(
    *,
    cpp_samples: list[float],
    cy_samples: list[float],
    cy_opt: str,
    max_ratio: float | None,
    guards: dict[str, object] | None = None,
) -> dict[str, object]:
    """Build a stable performance and guard summary payload."""

    cpp_best = min(cpp_samples)
    cy_best = min(cy_samples)
    ratio = cy_best / cpp_best if cpp_best else float("inf")
    violation = ratio_limit_violation(ratio, max_ratio)
    return {
        "cpp": {
            "opt": "-O2",
            "samples": cpp_samples,
            "best_seconds": cpp_best,
            "median_seconds": statistics.median(cpp_samples),
        },
        "cy": {
            "opt": cy_opt,
            "samples": cy_samples,
            "best_seconds": cy_best,
            "median_seconds": statistics.median(cy_samples),
        },
        "ratio": {
            "cy_best_over_cpp_best": ratio,
            "max_allowed": max_ratio,
            "passed": violation is None,
            "violation": violation,
        },
        "guards": guards or {},
    }


def extract_ir_function(ir: str, name: str) -> str:
    """Extract one named LLVM function from an IR module."""

    for match in FUNCTION_HEADER_RE.finditer(ir):
        if match.group(1) != name:
            continue
        next_match = FUNCTION_HEADER_RE.search(ir, match.end())
        end = next_match.start() if next_match else len(ir)
        return ir[match.start() : end]
    raise RuntimeError(f"Could not find LLVM IR function: {name}")


def inline_primitive_reference_pattern(
    symbols: frozenset[str],
) -> re.Pattern[str] | None:
    """Build the LLVM global-reference pattern for inline primitive symbols."""

    return llvm_global_name_reference_pattern(symbols)


def inline_primitive_residual_symbols(function_ir: str, symbols: frozenset[str]) -> list[str]:
    """Return inline primitive symbols still referenced by a function body."""

    symbol_ref_re = inline_primitive_reference_pattern(symbols)
    if symbol_ref_re is None:
        return []
    leaked: list[str] = []
    seen: set[str] = set()
    for match in symbol_ref_re.finditer(function_ir):
        symbol = matched_llvm_global_name(match)
        if symbol not in seen:
            seen.add(symbol)
            leaked.append(symbol)
    return leaked


def inline_primitive_o0_body_summary(
    ir: str, symbols: frozenset[str] | None = None
) -> dict[str, object]:
    """Validate direct O0 inline primitive definitions and return their summary."""

    if symbols is None:
        symbols = inline_primitive_symbols()
    if not symbols:
        raise RuntimeError("Inline primitive registry is empty")

    used: set[str] = set()
    invoked: set[str] = set()
    declared: set[str] = set()
    definitions: dict[str, str] = {}
    attribute_groups: dict[str, str] = {}
    for line in ir.splitlines():
        attribute_match = re.match(r"^attributes\s+#(\d+)\s*=\s*\{(.*)\}\s*$", line)
        if attribute_match:
            attribute_groups[attribute_match.group(1)] = attribute_match.group(2)
        call_match = LLVM_CALL_REF_RE.search(line)
        if call_match:
            symbol = matched_llvm_global_name(call_match)
            if symbol in symbols:
                used.add(symbol)
                if re.search(r"\binvoke\b", line):
                    invoked.add(symbol)
        define_match = LLVM_DEFINE_REF_RE.search(line)
        if define_match:
            symbol = matched_llvm_global_name(define_match, quoted_group=2, unquoted_group=3)
            if symbol in symbols:
                definitions[symbol] = line
        declare_match = LLVM_DECLARE_REF_RE.search(line)
        if declare_match:
            symbol = matched_llvm_global_name(declare_match)
            if symbol in symbols:
                declared.add(symbol)

    if not used:
        raise RuntimeError("Fibonacci O0 IR did not call any inline primitive")
    if invoked:
        preview = ", ".join(sorted(invoked)[:8])
        more = "" if len(invoked) <= 8 else f", ... ({len(invoked)} total)"
        raise RuntimeError(
            f"Inline primitive O0 call used invoke instead of direct call: {preview}{more}"
        )
    if declared:
        preview = ", ".join(sorted(declared)[:8])
        more = "" if len(declared) <= 8 else f", ... ({len(declared)} total)"
        raise RuntimeError(f"Inline primitive external declaration survived O0 IR: {preview}{more}")

    missing_defs = sorted(symbol for symbol in used if symbol not in definitions)
    if missing_defs:
        preview = ", ".join(missing_defs[:8])
        more = "" if len(missing_defs) <= 8 else f", ... ({len(missing_defs)} total)"
        raise RuntimeError(f"Inline primitive O0 call lacks a definition: {preview}{more}")

    required_attrs = ("internal", "alwaysinline", "nounwind", "readnone")

    def definition_with_attributes(definition: str) -> str:
        """Expand ``attributes #N`` references used by the native LLVM printer."""

        group_match = re.search(r"#(\d+)\s*\{?\s*$", definition)
        if group_match is None:
            return definition
        return f"{definition} {attribute_groups.get(group_match.group(1), '')}"

    bad_defs = sorted(
        symbol
        for symbol in used
        if any(
            not re.search(rf"\b{attr}\b", definition_with_attributes(definitions[symbol]))
            for attr in required_attrs
        )
    )
    if bad_defs:
        preview = ", ".join(bad_defs[:8])
        more = "" if len(bad_defs) <= 8 else f", ... ({len(bad_defs)} total)"
        raise RuntimeError(
            f"Inline primitive O0 definition is missing required attrs {required_attrs}: "
            + f"{preview}{more}"
        )

    return {
        "inline_body_module": True,
        "inline_primitive_symbol_count": len(symbols),
        "used_inline_primitive_no_invoke": True,
        "used_inline_primitive_required_attrs": True,
        "used_inline_primitive_symbol_count": len(used),
        "used_inline_primitive_symbols": sorted(used),
    }


def fibonacci_base_case_shape_violations(function_ir: str) -> list[str]:
    """Return violations of the optimized Fibonacci base-case shape."""

    violations: list[str] = []
    if not FIBONACCI_UNSIGNED_BASE_CASE_RE.search(function_ir):
        violations.append("fibonacci optimized base case is not an unsigned n < 2 exit")
    if FIBONACCI_SIGNED_LOOP_BASE_CASE_RE.search(function_ir):
        violations.append("fibonacci loop still contains signed n.tr < 2 base-case compare")
    return violations


def fibonacci_hot_path_check_summary(
    function_ir: str,
    primitive_symbols: frozenset[str] | None = None,
) -> dict[str, object]:
    """Summarize zero-cost and inline-primitive checks for the hot path."""

    function_ir = function_ir.lstrip()
    if primitive_symbols is None:
        primitive_symbols = inline_primitive_symbols()
    header = function_ir.splitlines()[0] if function_ir else ""
    residual_symbols = inline_primitive_residual_symbols(function_ir, primitive_symbols)
    return {
        "has_clean_signature": "__cy_legacy_exc_state" not in header,
        "has_no_explicit_exception_state_traffic": re.search(
            r"\bcall_exc_flag\b|__cy_legacy_exc_state", function_ir
        )
        is None,
        "has_no_invoke": re.search(r"\binvoke\b", function_ir) is None,
        "has_no_throw_object_construction": re.search(r"\bcy_throw\b|throw_exc_obj", function_ir)
        is None,
        "has_no_inline_primitive_residuals": not residual_symbols,
        "inline_primitive_residual_symbols": residual_symbols,
        "has_unsigned_base_case": FIBONACCI_UNSIGNED_BASE_CASE_RE.search(function_ir) is not None,
        "has_no_signed_loop_base_case": FIBONACCI_SIGNED_LOOP_BASE_CASE_RE.search(function_ir)
        is None,
        "has_plain_recursive_call": re.search(
            r"\b(?:tail\s+)?call\b[^\n]*@\"?fibonacci\"?\(", function_ir
        )
        is not None,
    }


def fibonacci_hot_path_violations(
    function_ir: str,
    primitive_symbols: frozenset[str] | None = None,
) -> list[str]:
    """Return human-readable failures from the Fibonacci hot-path checks."""

    checks = fibonacci_hot_path_check_summary(function_ir, primitive_symbols)
    violations: list[str] = []
    if not checks["has_clean_signature"]:
        violations.append("fibonacci signature still contains __cy_legacy_exc_state")
    if not checks["has_no_explicit_exception_state_traffic"]:
        violations.append("fibonacci body still contains explicit exception-state traffic")
    if not checks["has_no_invoke"]:
        violations.append("fibonacci hot path still contains invoke")
    if not checks["has_no_throw_object_construction"]:
        violations.append("fibonacci hot path contains inlined throw object construction")
    residual_symbols = cast(list[str], checks["inline_primitive_residual_symbols"])
    if residual_symbols:
        preview = ", ".join(residual_symbols[:8])
        more = "" if len(residual_symbols) <= 8 else f", ... ({len(residual_symbols)} total)"
        violations.append(
            f"fibonacci hot path still references inline primitive residuals: {preview}{more}"
        )
    if not checks["has_unsigned_base_case"]:
        violations.append("fibonacci optimized base case is not an unsigned n < 2 exit")
    if not checks["has_no_signed_loop_base_case"]:
        violations.append("fibonacci loop still contains signed n.tr < 2 base-case compare")
    if not checks["has_plain_recursive_call"]:
        violations.append("fibonacci recursive edge is not a plain call/tail call")
    return violations


def assert_clean_fibonacci_hot_path(ir: str) -> None:
    """Raise when the Fibonacci LLVM hot path violates its EH/primitive contract."""

    function_ir = extract_ir_function(ir, "fibonacci")
    violations = fibonacci_hot_path_violations(function_ir)
    if violations:
        details = "\n".join(f"- {violation}" for violation in violations)
        raise RuntimeError(f"Fibonacci hot-path IR guard failed:\n{details}")


def assert_clean_fibonacci_ir_module(ir: str, opt_level: str | int | None = 3) -> None:
    """Raise when the full Fibonacci IR module fails its guard contract."""

    assert_clean_fibonacci_hot_path(ir)
    assert_no_inline_primitive_calls(ir, opt_level)


def fibonacci_ir_guard_summary(ir: str, opt_level: str | int | None = 3) -> dict[str, object]:
    """Validate Fibonacci IR and return the machine-readable guard summary."""

    function_ir = extract_ir_function(ir, "fibonacci")
    hot_path_checks = fibonacci_hot_path_check_summary(function_ir)
    violations = fibonacci_hot_path_violations(function_ir)
    if violations:
        details = "\n".join(f"- {violation}" for violation in violations)
        raise RuntimeError(f"Fibonacci hot-path IR guard failed:\n{details}")
    assert_no_inline_primitive_calls(ir, opt_level)
    return {
        "hot_path": True,
        "hot_path_checks": {
            **hot_path_checks,
            "violations": [],
        },
        "inline_primitive_module": True,
        "inline_primitive_symbol_count": len(inline_primitive_symbols()),
    }


def extract_assembly_function(assembly: str, name: str) -> str:
    """Extract one named native assembly function from a disassembly listing."""

    marker = f"_{name}:"
    start = assembly.find(marker)
    if start == -1:
        marker = f"{name}:"
        start = assembly.find(marker)
    if start == -1:
        raise RuntimeError(f"Could not find assembly function: {name}")
    next_symbol = re.search(
        r"^_[A-Za-z_][A-Za-z0-9_]*:", assembly[start + len(marker) :], re.MULTILINE
    )
    if next_symbol is None:
        next_symbol = re.search(
            r"^[A-Za-z_][A-Za-z0-9_]*:", assembly[start + len(marker) :], re.MULTILINE
        )
    if next_symbol is None:
        return assembly[start:]
    return assembly[start : start + len(marker) + next_symbol.start()]


def assert_direct_native_fibonacci_call(executable: Path) -> None:
    """Validate that a Darwin executable uses a direct recursive Fibonacci call."""

    if platform.system() != "Darwin":
        return
    result = subprocess.run(
        ["otool", "-tvV", str(executable)],
        text=True,
        capture_output=True,
        check=True,
    )
    function_asm = extract_assembly_function(result.stdout, "fibonacci")
    assert_direct_native_fibonacci_assembly(function_asm)


def assert_direct_native_fibonacci_assembly(function_asm: str) -> None:
    """Validate direct and non-indirect recursive calls in native assembly."""

    if not DIRECT_FIBONACCI_CALL_RE.search(function_asm):
        raise RuntimeError("Native fibonacci assembly does not contain direct recursive call")
    indirect = INDIRECT_CALL_RE.search(function_asm)
    if indirect is not None:
        raise RuntimeError(
            f"Native fibonacci assembly still contains indirect call: {indirect.group(0)}"
        )


def _run_ir_guard(cy_opt: str) -> dict[str, object]:
    ir = _run(["./cy", "ir", cy_opt, "benchmarks/fibonacci/fibonacci.cy"])
    return fibonacci_ir_guard_summary(ir, cy_opt)


def _run_o0_inline_body_guard() -> dict[str, object]:
    ir = _run(["./cy", "ir", "-O0", "benchmarks/fibonacci/fibonacci.cy"])
    return inline_primitive_o0_body_summary(ir)


def _run_native_guard(cy_opt: str) -> None:
    if platform.system() != "Darwin":
        return
    with tempfile.TemporaryDirectory(prefix="cy-fibonacci-native-") as tmp:
        exe = Path(tmp) / "fibonacci"
        _run_quiet(["./cy", "build", cy_opt, "benchmarks/fibonacci/fibonacci.cy", "-o", str(exe)])
        assert_direct_native_fibonacci_call(exe)


def run_fibonacci_guards(
    *,
    ir_guard_opt: str,
    extra_ir_guard_opts: list[str] | None = None,
    skip_ir_guard: bool,
    skip_native_guard: bool,
) -> dict[str, object]:
    """Run requested IR, O0 inline-body, and native Fibonacci guards."""

    native_platform = platform.system()
    native_skipped = skip_native_guard or native_platform != "Darwin"
    native_skip_reason = None
    if skip_native_guard:
        native_skip_reason = "disabled"
    elif native_platform != "Darwin":
        native_skip_reason = "non-darwin"

    ir_checks: dict[str, object] = {}
    o0_checks: dict[str, object] = {}
    extra_ir_guards: list[dict[str, object]] = []
    if not skip_ir_guard:
        o0_checks = _run_o0_inline_body_guard()
        ir_checks = _run_ir_guard(ir_guard_opt)
        for opt in extra_ir_guard_opts or []:
            extra_ir_guards.append(
                {
                    "opt": opt,
                    "skipped": False,
                    "skip_reason": None,
                    "passed": True,
                    "checks": _run_ir_guard(opt),
                }
            )
    if not native_skipped:
        _run_native_guard(ir_guard_opt)

    return {
        "ir": {
            "opt": ir_guard_opt,
            "skipped": skip_ir_guard,
            "skip_reason": "disabled" if skip_ir_guard else None,
            "passed": not skip_ir_guard,
            "checks": ir_checks,
        },
        "ir_o0": {
            "opt": "-O0",
            "skipped": skip_ir_guard,
            "skip_reason": "disabled" if skip_ir_guard else None,
            "passed": not skip_ir_guard,
            "checks": o0_checks,
        },
        "ir_extra": extra_ir_guards,
        "native": {
            "opt": ir_guard_opt,
            "platform": native_platform,
            "skipped": native_skipped,
            "skip_reason": native_skip_reason,
            "passed": not native_skipped,
        },
    }


def main() -> int:
    """Run the benchmark comparison and emit a machine-readable summary."""

    class _Arguments(Protocol):
        runs: int
        cy_opt: str
        ir_guard_opt: str
        extra_ir_guard_opt: list[str]
        skip_ir_guard: bool
        skip_native_guard: bool
        max_ratio: float | None
        cpp_exe: Path | None
        summary_json: Path | None

    parser = argparse.ArgumentParser()
    _ = parser.add_argument("--runs", type=int, default=3)
    _ = parser.add_argument("--cy-opt", default="-O3")
    _ = parser.add_argument(
        "--ir-guard-opt",
        default="-O3",
        help="Optimization level used for the fibonacci hot-path IR cleanliness check.",
    )
    _ = parser.add_argument(
        "--extra-ir-guard-opt",
        action="append",
        default=[],
        help=(
            "Additional optimization level for the fibonacci IR cleanliness check. Can be repeated."
        ),
    )
    _ = parser.add_argument(
        "--skip-ir-guard",
        action="store_true",
        help="Skip the optimized fibonacci hot-path IR cleanliness check.",
    )
    _ = parser.add_argument(
        "--skip-native-guard",
        action="store_true",
        help="Skip the native fibonacci assembly direct-call check.",
    )
    _ = parser.add_argument(
        "--max-ratio",
        type=float,
        default=None,
        help=(
            "Fail if the best reported Cy time divided by the best reported C++ time "
            "exceeds this value."
        ),
    )
    _ = parser.add_argument(
        "--cpp-exe",
        type=Path,
        default=None,
        help=(
            "Path to a prebuilt C++ fibonacci baseline executable. Defaults to "
            "CY_FIBONACCI_CPP_EXE or ./fibonacci_cpp. This script does not invoke clang++."
        ),
    )
    _ = parser.add_argument(
        "--summary-json",
        type=Path,
        default=None,
        help="Write a machine-readable benchmark summary to this JSON file.",
    )
    args = cast(_Arguments, cast(object, parser.parse_args()))

    if args.runs <= 0:
        raise SystemExit("--runs must be positive")
    try:
        _ = ratio_limit_violation(1.0, args.max_ratio)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc

    guards = run_fibonacci_guards(
        ir_guard_opt=args.ir_guard_opt,
        extra_ir_guard_opts=args.extra_ir_guard_opt,
        skip_ir_guard=args.skip_ir_guard,
        skip_native_guard=args.skip_native_guard,
    )

    try:
        cpp_exe = resolve_cpp_baseline_exe(args.cpp_exe)
    except FileNotFoundError as exc:
        raise SystemExit(str(exc)) from exc
    cpp = _samples([str(cpp_exe)], args.runs)
    cy = _samples(["./cy", "run", args.cy_opt, "benchmarks/fibonacci/fibonacci.cy"], args.runs)

    cpp_best = min(cpp)
    cy_best = min(cy)
    ratio = cy_best / cpp_best if cpp_best else float("inf")
    cpp_median = statistics.median(cpp)
    cy_median = statistics.median(cy)
    summary = build_performance_summary(
        cpp_samples=cpp,
        cy_samples=cy,
        cy_opt=args.cy_opt,
        max_ratio=args.max_ratio,
        guards=guards,
    )
    violation = ratio_limit_violation(ratio, args.max_ratio)

    if args.summary_json is not None:
        args.summary_json.parent.mkdir(parents=True, exist_ok=True)
        _ = args.summary_json.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")

    print(f"C++ -O2 reported times: {cpp}")
    print(f"Cy {args.cy_opt} reported times: {cy}")
    print(f"C++ best: {cpp_best:.6f}s")
    print(f"Cy best: {cy_best:.6f}s")
    print(f"Cy/C++ best ratio: {ratio:.3f}x")
    print(f"C++ median: {cpp_median:.6f}s")
    print(f"Cy median: {cy_median:.6f}s")
    if violation is not None:
        print(violation, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
