"""Command-line interface for the compiler/runtime optimization gate."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Mapping
from importlib import import_module
from pathlib import Path
from typing import Protocol, cast

from tools.compiler_gate_policy import (
    DEFAULT_CY_GLOBS,
    DEFAULT_EXTRA_IR_GUARD_OPTS,
    ROOT,
)

__all__: list[str] = []


class _Arguments(Protocol):
    """Declare the parsed argument shape for the compiler gate CLI."""

    root: Path
    runs: int
    cy_opt: str
    ir_guard_opt: str
    extra_ir_guard_opt: list[str] | None
    max_ratio: float | None
    cpp_exe: Path | None
    cy_glob: list[str] | None
    summary_json: Path | None


class _RunGate(Protocol):
    """Declare the lazy-imported compiler gate invocation contract."""

    def __call__(
        self,
        *,
        root: Path,
        runs: int,
        cy_opt: str,
        ir_guard_opt: str,
        extra_ir_guard_opts: list[str],
        max_ratio: float | None,
        cy_globs: list[str],
        cpp_exe: Path | None,
    ) -> dict[str, object]: ...


class _GateModule(Protocol):
    """Declare the minimal facade exposed by the lazy-imported module."""

    run_gate: _RunGate


def _mapping(value: object) -> Mapping[str, object]:
    """Narrow a gate payload to a safely readable string-keyed mapping."""

    return cast(Mapping[str, object], value) if isinstance(value, Mapping) else {}


def main() -> int:
    """Execute the CLI entry point.

    Returns:
        Process exit code.
    """
    parser = argparse.ArgumentParser()
    _ = parser.add_argument("--root", type=Path, default=ROOT)
    _ = parser.add_argument("--runs", type=int, default=3)
    _ = parser.add_argument("--cy-opt", default="-O3")
    _ = parser.add_argument("--ir-guard-opt", default="-O3")
    _ = parser.add_argument(
        "--extra-ir-guard-opt",
        action="append",
        default=None,
        help="Additional optimization level for the Fibonacci IR guard. Defaults to -O1 and -O2.",
    )
    _ = parser.add_argument("--max-ratio", type=float, default=1.25)
    _ = parser.add_argument(
        "--cpp-exe",
        type=Path,
        default=None,
        help=(
            "Optional prebuilt C++ fibonacci baseline executable passed through "
            "to compare_fibonacci_perf.py."
        ),
    )
    _ = parser.add_argument(
        "--cy-glob",
        action="append",
        default=None,
        help="Cy source glob for the exception ABI audit. Defaults to the repository sample set.",
    )
    _ = parser.add_argument(
        "--summary-json",
        type=Path,
        default=None,
        help="Write a combined machine-readable gate summary to this JSON file.",
    )
    args = cast(_Arguments, cast(object, parser.parse_args()))

    if args.runs <= 0:
        raise SystemExit("--runs must be positive")
    if args.max_ratio is not None and args.max_ratio <= 0:
        raise SystemExit("--max-ratio must be positive")

    root = args.root.resolve()
    gate_module = cast(
        _GateModule,
        cast(object, import_module("tools.compiler_runtime_optimization_gate")),
    )

    summary = gate_module.run_gate(
        root=root,
        runs=args.runs,
        cy_opt=args.cy_opt,
        ir_guard_opt=args.ir_guard_opt,
        extra_ir_guard_opts=args.extra_ir_guard_opt or list(DEFAULT_EXTRA_IR_GUARD_OPTS),
        max_ratio=args.max_ratio,
        cy_globs=args.cy_glob or list(DEFAULT_CY_GLOBS),
        cpp_exe=args.cpp_exe,
    )
    if args.summary_json is not None:
        args.summary_json.parent.mkdir(parents=True, exist_ok=True)
        _ = args.summary_json.write_text(
            json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )

    exception_totals = _mapping(
        _mapping(_mapping(summary.get("exception_abi")).get("cy_sources")).get("totals")
    )
    fibonacci_ratio = _mapping(_mapping(summary.get("fibonacci")).get("ratio")).get(
        "cy_best_over_cpp_best"
    )
    print(f"Compiler/runtime optimization gate: {'passed' if summary['passed'] else 'failed'}")
    if exception_totals:
        print(
            "Exception ABI audit: "
            + f"files={exception_totals.get('files')}, "
            + f"explicit_files={exception_totals.get('explicit_files')}, "
            + f"marker_files={exception_totals.get('marker_files')}, "
            + f"error_files={exception_totals.get('error_files')}, "
            + f"legacy_callable_targets={exception_totals.get('legacy_callable_storage_targets')}"
        )
    if isinstance(fibonacci_ratio, (int, float)):
        print(f"Fibonacci Cy/C++ best ratio: {fibonacci_ratio:.3f}x")
    primitive_support = _mapping(summary.get("primitive_support"))
    primitive_count = primitive_support.get("inline_primitive_symbol_count")
    if isinstance(primitive_count, int):
        print(f"Inline primitive registry: symbols={primitive_count}")
    external_lifecycle = _mapping(summary.get("external_lifecycle"))
    if "passed" in external_lifecycle:
        print(
            "External lifecycle cleanup: "
            + f"{'passed' if external_lifecycle.get('passed') else 'failed'}"
        )
    commands = _mapping(summary.get("commands"))
    for name, command_value in commands.items():
        command = _mapping(command_value)
        if not command["passed"]:
            print(
                f"{name} failed with returncode={command['returncode']}",
                file=sys.stderr,
            )
            if command["error"]:
                print(command["error"], file=sys.stderr)
            if command["stderr"]:
                print(str(command["stderr"]).rstrip(), file=sys.stderr)
    return 0 if cast(bool, summary.get("passed", False)) else 1
