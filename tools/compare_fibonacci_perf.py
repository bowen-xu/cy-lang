"""Compare reported fibonacci benchmark times for Cy and C++."""

from __future__ import annotations

import argparse
import platform
import re
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cyc.optimization import inline_primitive_symbols, llvm_global_name_reference_pattern, matched_llvm_global_name

TIME_RE = re.compile(r"执行时间\s+([0-9.]+)\s*秒")
FUNCTION_HEADER_RE = re.compile(r"^define\b.*@\"?([A-Za-z_][A-Za-z0-9_]*)\"?\(", re.MULTILINE)
DIRECT_FIBONACCI_CALL_RE = re.compile(r"\b(?:bl|callq?|jmpq?)\s+_?fibonacci\b")
INDIRECT_CALL_RE = re.compile(r"\b(?:blr|br\s+x[0-9]+|callq?\s+\*|jmpq?\s+\*)")


def _run(cmd: list[str]) -> str:
    result = subprocess.run(cmd, cwd=ROOT, text=True, capture_output=True, check=True)
    return result.stdout


def _run_quiet(cmd: list[str]) -> None:
    subprocess.run(cmd, cwd=ROOT, text=True, capture_output=True, check=True)


def _reported_time(output: str) -> float:
    match = TIME_RE.search(output)
    if not match:
        raise RuntimeError(f"Could not parse reported time from output:\n{output}")
    return float(match.group(1))


def _samples(cmd: list[str], runs: int) -> list[float]:
    return [_reported_time(_run(cmd)) for _ in range(runs)]


def ratio_limit_violation(ratio: float, max_ratio: float | None) -> str | None:
    if max_ratio is None:
        return None
    if max_ratio <= 0:
        raise ValueError("--max-ratio must be positive")
    if ratio > max_ratio:
        return f"Cy/C++ best ratio {ratio:.3f}x exceeds max allowed {max_ratio:.3f}x"
    return None


def extract_ir_function(ir: str, name: str) -> str:
    for match in FUNCTION_HEADER_RE.finditer(ir):
        if match.group(1) != name:
            continue
        next_match = FUNCTION_HEADER_RE.search(ir, match.end())
        end = next_match.start() if next_match else len(ir)
        return ir[match.start():end]
    raise RuntimeError(f"Could not find LLVM IR function: {name}")


def inline_primitive_reference_pattern(symbols: frozenset[str]) -> re.Pattern[str] | None:
    return llvm_global_name_reference_pattern(symbols)


def inline_primitive_residual_symbols(function_ir: str, symbols: frozenset[str]) -> list[str]:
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


def fibonacci_hot_path_violations(
    function_ir: str,
    primitive_symbols: frozenset[str] | None = None,
) -> list[str]:
    function_ir = function_ir.lstrip()
    if primitive_symbols is None:
        primitive_symbols = inline_primitive_symbols()
    violations: list[str] = []
    header = function_ir.splitlines()[0] if function_ir else ""
    if "__cy_exc_state" in header:
        violations.append("fibonacci signature still contains __cy_exc_state")
    if re.search(r"\bcall_exc_flag\b|__cy_exc_state", function_ir):
        violations.append("fibonacci body still contains explicit exception-state traffic")
    if re.search(r"\binvoke\b", function_ir):
        violations.append("fibonacci hot path still contains invoke")
    residual_symbols = inline_primitive_residual_symbols(function_ir, primitive_symbols)
    if residual_symbols:
        preview = ", ".join(residual_symbols[:8])
        more = "" if len(residual_symbols) <= 8 else f", ... ({len(residual_symbols)} total)"
        violations.append(f"fibonacci hot path still references inline primitive residuals: {preview}{more}")
    if not re.search(r"\b(?:tail\s+)?call\b[^\n]*@\"?fibonacci\"?\(", function_ir):
        violations.append("fibonacci recursive edge is not a plain call/tail call")
    return violations


def assert_clean_fibonacci_hot_path(ir: str) -> None:
    function_ir = extract_ir_function(ir, "fibonacci")
    violations = fibonacci_hot_path_violations(function_ir)
    if violations:
        details = "\n".join(f"- {violation}" for violation in violations)
        raise RuntimeError(f"Fibonacci hot-path IR guard failed:\n{details}")


def extract_assembly_function(assembly: str, name: str) -> str:
    marker = f"_{name}:"
    start = assembly.find(marker)
    if start == -1:
        marker = f"{name}:"
        start = assembly.find(marker)
    if start == -1:
        raise RuntimeError(f"Could not find assembly function: {name}")
    next_symbol = re.search(r"^_[A-Za-z_][A-Za-z0-9_]*:", assembly[start + len(marker):], re.MULTILINE)
    if next_symbol is None:
        next_symbol = re.search(r"^[A-Za-z_][A-Za-z0-9_]*:", assembly[start + len(marker):], re.MULTILINE)
    if next_symbol is None:
        return assembly[start:]
    return assembly[start:start + len(marker) + next_symbol.start()]


def assert_direct_native_fibonacci_call(executable: Path) -> None:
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
    if not DIRECT_FIBONACCI_CALL_RE.search(function_asm):
        raise RuntimeError("Native fibonacci assembly does not contain direct recursive call")
    indirect = INDIRECT_CALL_RE.search(function_asm)
    if indirect is not None:
        raise RuntimeError(f"Native fibonacci assembly still contains indirect call: {indirect.group(0)}")


def _run_ir_guard(cy_opt: str) -> None:
    ir = _run(["./cy", "ir", cy_opt, "fibonacci.cy"])
    assert_clean_fibonacci_hot_path(ir)


def _run_native_guard(cy_opt: str) -> None:
    if platform.system() != "Darwin":
        return
    with tempfile.TemporaryDirectory(prefix="cy-fibonacci-native-") as tmp:
        exe = Path(tmp) / "fibonacci"
        _run_quiet(["./cy", "build", cy_opt, "fibonacci.cy", "-o", str(exe)])
        assert_direct_native_fibonacci_call(exe)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--cy-opt", default="-O3")
    parser.add_argument(
        "--ir-guard-opt",
        default="-O3",
        help="Optimization level used for the fibonacci hot-path IR cleanliness check.",
    )
    parser.add_argument(
        "--skip-ir-guard",
        action="store_true",
        help="Skip the optimized fibonacci hot-path IR cleanliness check.",
    )
    parser.add_argument(
        "--skip-native-guard",
        action="store_true",
        help="Skip the native fibonacci assembly direct-call check.",
    )
    parser.add_argument(
        "--max-ratio",
        type=float,
        default=None,
        help="Fail if the best reported Cy time divided by the best reported C++ time exceeds this value.",
    )
    args = parser.parse_args()

    if args.runs <= 0:
        raise SystemExit("--runs must be positive")
    try:
        ratio_limit_violation(1.0, args.max_ratio)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc

    if not args.skip_ir_guard:
        _run_ir_guard(args.ir_guard_opt)
    if not args.skip_native_guard:
        _run_native_guard(args.ir_guard_opt)

    with tempfile.TemporaryDirectory(prefix="cy-fibonacci-") as tmp:
        cpp_exe = Path(tmp) / "fibonacci"
        _run(["clang++", "-O2", "fibonacci.cpp", "-o", str(cpp_exe)])
        cpp = _samples([str(cpp_exe)], args.runs)
        cy = _samples(["./cy", "run", args.cy_opt, "fibonacci.cy"], args.runs)

    cpp_best = min(cpp)
    cy_best = min(cy)
    ratio = cy_best / cpp_best if cpp_best else float("inf")

    print(f"C++ -O2 reported times: {cpp}")
    print(f"Cy {args.cy_opt} reported times: {cy}")
    print(f"C++ best: {cpp_best:.6f}s")
    print(f"Cy best: {cy_best:.6f}s")
    print(f"Cy/C++ best ratio: {ratio:.3f}x")
    print(f"C++ median: {statistics.median(cpp):.6f}s")
    print(f"Cy median: {statistics.median(cy):.6f}s")
    violation = ratio_limit_violation(ratio, args.max_ratio)
    if violation is not None:
        print(violation, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
