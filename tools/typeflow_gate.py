"""Run the pinned TypeFlow verification gates used before Cy integration.

The gate list intentionally mirrors the current coverage matrix so CI and
manual checks can use one stable entry point instead of copying long command
lines from docs.
"""

from __future__ import annotations

import argparse
import glob
import os
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import cast

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from tools.typeflow_gate_models import TypeFlowGate, TypeFlowGatePreset
from tools.typeflow_gate_runner import (
    list_gates,
    list_presets,
    run_gates,
    run_gates_json,
)

__all__: list[str] = [
    "INTEGRATION_APPLY_VALIDATION_OFFSETS",
    "ROOT",
    "STABLE_INTEGRATION_ENFORCEMENT_OFFSETS",
    "STABLE_INTEGRATION_FILE_CORPORA",
    "TypeFlowGate",
    "TypeFlowGatePreset",
    "default_gates",
    "default_presets",
    "gate_map",
    "list_gates",
    "list_presets",
    "main",
    "preset_map",
    "run_gates",
    "run_gates_json",
    "select_gates",
]

STABLE_INTEGRATION_ENFORCEMENT_OFFSETS = (0, 100, 200, 300, 500, 700, 800, 1200)
INTEGRATION_APPLY_VALIDATION_OFFSETS = (400, 600, 900, 1000, 1100)
STABLE_INTEGRATION_FILE_CORPORA = (
    (
        "class-assign",
        os.path.join("tests", "integration", "test_class_assign_integration.py"),
    ),
    (
        "container",
        os.path.join("tests", "integration", "test_container_integration.py"),
    ),
    ("cref", os.path.join("tests", "integration", "test_cref_integration.py")),
    (
        "exception",
        os.path.join("tests", "integration", "test_exception_integration.py"),
    ),
    (
        "heap-lifecycle",
        os.path.join("tests", "integration", "test_heap_lifecycle_integration.py"),
    ),
    (
        "operator-overload",
        os.path.join("tests", "integration", "test_operator_overload_integration.py"),
    ),
    (
        "reflection",
        os.path.join("tests", "integration", "test_reflection_integration.py"),
    ),
    ("ref-uref", os.path.join("tests", "integration", "test_ref_uref_integration.py")),
    (
        "scope-semantics",
        os.path.join("tests", "integration", "test_scope_semantics_integration.py"),
    ),
    (
        "sequence-iterator",
        os.path.join("tests", "integration", "test_sequence_iterator_integration.py"),
    ),
    ("string", os.path.join("tests", "integration", "test_string_integration.py")),
    ("vref", os.path.join("tests", "integration", "test_vref_integration.py")),
)


@dataclass(frozen=True, slots=True)
class _Arguments:
    """Hold parsed arguments for the TypeFlow gate CLI."""

    gates: list[str]
    categories: list[str]
    presets: list[str]
    list_gates: bool
    list_presets: bool
    dry_run: bool
    json: bool
    keep_going: bool


def _python() -> str:
    return sys.executable


def _report_gate_command(*args: str) -> tuple[str, ...]:
    return (_python(), os.path.join("tools", "typeflow_report_semantic_hir.py"), *args)


def _strict_report_gate(*paths: str) -> tuple[str, ...]:
    return _report_gate_command(
        *paths,
        "--summary-only",
        "--fail-on-failure",
        "--fail-on-bug",
        "--include-typeflow-diagnostics",
        "--include-lowering-issues",
        "--fail-on-typeflow-diagnostic",
        "--fail-on-lowering-issue",
    )


def _suggestion_gate(*paths: str) -> tuple[str, ...]:
    return _report_gate_command(
        *paths,
        "--summary-only",
        "--suggest-annotations",
        "--fail-on-annotation-suggestion",
        "--all-return-sites",
    )


def _enforcement_gate(*paths: str) -> tuple[str, ...]:
    return _report_gate_command(
        *paths,
        "--summary-only",
        "--enforce-annotations",
        "--all-return-sites",
    )


def _integration_chunk_gate(offset: int, limit: int = 100) -> tuple[str, ...]:
    return _report_gate_command(
        "--python-test-corpus",
        os.path.join("tests", "integration"),
        "--offset",
        str(offset),
        "--limit",
        str(limit),
        "--summary-only",
        "--fail-on-failure",
        "--fail-on-bug",
        "--skip-unsafe-python-tests",
        "--include-typeflow-diagnostics",
        "--include-lowering-issues",
        "--fail-on-typeflow-diagnostic",
        "--fail-on-lowering-issue",
    )


def _integration_file_corpus_gate(path: str) -> tuple[str, ...]:
    return _report_gate_command(
        "--python-test-corpus",
        path,
        "--summary-only",
        "--fail-on-failure",
        "--fail-on-bug",
        "--skip-unsafe-python-tests",
        "--include-typeflow-diagnostics",
        "--include-lowering-issues",
        "--fail-on-typeflow-diagnostic",
        "--fail-on-lowering-issue",
        "--per-file-timeout",
        "10",
    )


def _integration_chunk_enforcement_gate(offset: int, limit: int = 100) -> tuple[str, ...]:
    return _report_gate_command(
        "--python-test-corpus",
        os.path.join("tests", "integration"),
        "--offset",
        str(offset),
        "--limit",
        str(limit),
        "--summary-only",
        "--skip-unsafe-python-tests",
        "--enforce-annotations",
        "--all-return-sites",
    )


def _integration_chunk_apply_validation_gate(offset: int, limit: int = 100) -> tuple[str, ...]:
    return _report_gate_command(
        "--python-test-corpus",
        os.path.join("tests", "integration"),
        "--offset",
        str(offset),
        "--limit",
        str(limit),
        "--summary-only",
        "--skip-unsafe-python-tests",
        "--suggest-annotations",
        "--all-return-sites",
        "--validate-annotation-apply",
        "--fail-on-annotation-apply-validation",
    )


def _root_cy_paths() -> tuple[str, ...]:
    return tuple(sorted(os.path.basename(path) for path in glob.glob(os.path.join(ROOT, "*.cy"))))


def default_gates() -> tuple[TypeFlowGate, ...]:
    """Provide the tooling-layer default_gates operation."""
    gates: list[TypeFlowGate] = [
        TypeFlowGate(
            "unit-core",
            "unit",
            "Core TypeFlow unit, fixture, and semantic-HIR adapter tests.",
            (
                _python(),
                "-m",
                "unittest",
                "tests.unit.test_typeflow",
                "tests.unit.test_typeflow_fixtures",
                "tests.unit.test_typeflow_module_initialization",
                "tests.unit.test_typeflow_cy_hir_adapter",
                "tests.unit.test_typeflow_cy_bridge",
                "tests.unit.test_typeflow_gate",
            ),
        ),
        TypeFlowGate(
            "hir-coverage",
            "adapter-coverage",
            "Fast Cy HIR node surface coverage audit for the TypeFlow adapter.",
            (
                _python(),
                "-m",
                "unittest",
                (
                    "tests.unit.test_typeflow_cy_hir_adapter.CyHIRAdapterTests."
                    "test_adapter_declares_coverage_for_all_current_cy_hir_node_classes"
                ),
            ),
        ),
    ]
    for path in (
        "examples",
        os.path.join("examples", "overload_model"),
        "builtins",
        os.path.join("web", "examples"),
    ):
        gate_slug = path.replace(os.sep, "-")
        gates.append(
            TypeFlowGate(
                f"report-{gate_slug}",
                "source-report",
                f"Strict report-mode gate for {path}.",
                _strict_report_gate(path),
            )
        )
        gates.append(
            TypeFlowGate(
                f"suggest-{gate_slug}",
                "source-suggest",
                f"Annotation-suggestion no-op gate for {path}.",
                _suggestion_gate(path),
            )
        )
        gates.append(
            TypeFlowGate(
                f"enforce-{gate_slug}",
                "source-enforce",
                f"Selected enforcement audit for {path}.",
                _enforcement_gate(path),
            )
        )
    gates.extend(
        (
            TypeFlowGate(
                "report-root-cy",
                "source-report",
                "Strict report-mode gate for repository-root .cy sources.",
                _strict_report_gate(*_root_cy_paths()),
            ),
            TypeFlowGate(
                "suggest-root-cy",
                "source-suggest",
                "Annotation-suggestion no-op gate for repository-root .cy sources.",
                _suggestion_gate(*_root_cy_paths()),
            ),
            TypeFlowGate(
                "enforce-root-cy",
                "source-enforce",
                "Selected enforcement audit for repository-root .cy sources.",
                _enforcement_gate(*_root_cy_paths()),
            ),
            TypeFlowGate(
                "report-optimization-cli-corpus",
                "integration-focused",
                "Report gate for positive embedded Cy corpus in test_optimization_cli.py.",
                _report_gate_command(
                    "--python-test-corpus",
                    os.path.join("tests", "integration", "test_optimization_cli.py"),
                    "--summary-only",
                    "--fail-on-failure",
                    "--fail-on-bug",
                ),
            ),
        )
    )
    for slug, path in STABLE_INTEGRATION_FILE_CORPORA:
        gates.append(
            TypeFlowGate(
                f"report-integration-{slug}-corpus",
                "integration-file-corpus",
                f"Strict report gate for positive embedded Cy corpus in {path}.",
                _integration_file_corpus_gate(path),
            )
        )
    for offset in range(0, 1300, 100):
        gates.append(
            TypeFlowGate(
                f"integration-chunk-{offset}",
                "integration-chunk",
                f"Directory-level tests/integration embedded Cy corpus chunk at offset {offset}.",
                _integration_chunk_gate(offset),
            )
        )
    for offset in STABLE_INTEGRATION_ENFORCEMENT_OFFSETS:
        gates.append(
            TypeFlowGate(
                f"enforce-integration-chunk-{offset}",
                "integration-enforce",
                (
                    f"Selected enforcement audit for tests/integration embedded Cy corpus "
                    f"chunk at offset {offset}."
                ),
                _integration_chunk_enforcement_gate(offset),
            )
        )
    for offset in INTEGRATION_APPLY_VALIDATION_OFFSETS:
        gates.append(
            TypeFlowGate(
                f"apply-validate-integration-chunk-{offset}",
                "integration-apply-validation",
                (
                    f"In-memory annotation-apply validation for tests/integration embedded "
                    f"Cy corpus chunk at offset {offset}."
                ),
                _integration_chunk_apply_validation_gate(offset),
            )
        )
    return tuple(gates)


def gate_map(gates: Iterable[TypeFlowGate] | None = None) -> dict[str, TypeFlowGate]:
    """Provide the tooling-layer gate_map operation."""
    return {gate.name: gate for gate in (tuple(gates) if gates is not None else default_gates())}


def default_presets(
    gates: Sequence[TypeFlowGate] | None = None,
) -> tuple[TypeFlowGatePreset, ...]:
    """Provide the tooling-layer default_presets operation."""
    available = tuple(gates) if gates is not None else default_gates()
    all_gate_names = tuple(gate.name for gate in available)
    integration_gate_names = tuple(
        gate.name
        for gate in available
        if gate.category in {"integration-focused", "integration-file-corpus", "integration-chunk"}
    )
    integration_file_corpus_gate_names = tuple(
        gate.name for gate in available if gate.category == "integration-file-corpus"
    )
    integration_enforcement_gate_names = tuple(
        gate.name for gate in available if gate.category == "integration-enforce"
    )
    integration_apply_validation_gate_names = tuple(
        gate.name for gate in available if gate.category == "integration-apply-validation"
    )
    return (
        TypeFlowGatePreset(
            "smoke",
            (
                "Fast local and pull-request gate: core unit coverage plus smallest real-source "
                "report gates."
            ),
            ("hir-coverage", "unit-core", "report-builtins", "report-root-cy"),
        ),
        TypeFlowGatePreset(
            "smoke-plus",
            (
                "Expanded local gate: smoke plus one embedded integration corpus and all "
                "stable integration chunks."
            ),
            (
                "hir-coverage",
                "unit-core",
                "report-builtins",
                "report-root-cy",
                "report-optimization-cli-corpus",
                "integration-chunk-0",
                "integration-chunk-100",
                "integration-chunk-200",
                "integration-chunk-300",
                "integration-chunk-400",
                "integration-chunk-500",
                "integration-chunk-600",
                "integration-chunk-700",
                "integration-chunk-800",
                "integration-chunk-900",
                "integration-chunk-1000",
                "integration-chunk-1100",
                "integration-chunk-1200",
            ),
        ),
        TypeFlowGatePreset(
            "source",
            "All checked-in Cy source report, suggestion, and selected-enforcement gates.",
            categories=("source-report", "source-suggest", "source-enforce"),
        ),
        TypeFlowGatePreset(
            "integration",
            "Embedded integration corpus gates, including stable directory chunks.",
            integration_gate_names,
        ),
        TypeFlowGatePreset(
            "integration-corpus",
            "Focused per-file embedded integration corpus gates.",
            integration_file_corpus_gate_names,
        ),
        TypeFlowGatePreset(
            "integration-enforce",
            "Selected TypeFlow-authoritative enforcement gates for green integration chunks.",
            integration_enforcement_gate_names,
        ),
        TypeFlowGatePreset(
            "integration-apply",
            (
                "In-memory TypeFlow annotation-apply validation gates for known pending "
                "integration chunks."
            ),
            integration_apply_validation_gate_names,
        ),
        TypeFlowGatePreset(
            "ci",
            "Complete pinned TypeFlow pre-integration gate set.",
            all_gate_names,
        ),
    )


def preset_map(
    presets: Iterable[TypeFlowGatePreset] | None = None,
    gates: Sequence[TypeFlowGate] | None = None,
) -> dict[str, TypeFlowGatePreset]:
    """Provide the tooling-layer preset_map operation."""
    return {
        preset.name: preset
        for preset in (tuple(presets) if presets is not None else default_presets(gates))
    }


def _argument_parser() -> argparse.ArgumentParser:
    """Build the TypeFlow gate CLI argument parser."""

    parser = argparse.ArgumentParser(description="Run pinned TypeFlow verification gates.")
    _ = parser.add_argument(
        "gates", nargs="*", help="Specific gate name(s) to run. Defaults to all gates."
    )
    _ = parser.add_argument(
        "--category",
        action="append",
        default=[],
        help="Run all gates in this category. May be repeated.",
    )
    _ = parser.add_argument(
        "--preset",
        action="append",
        default=[],
        help="Run a named gate preset. May be repeated.",
    )
    _ = parser.add_argument("--list", action="store_true", help="List available gates and exit.")
    _ = parser.add_argument(
        "--list-presets",
        action="store_true",
        help="List available gate presets and exit.",
    )
    _ = parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print selected commands without running them.",
    )
    _ = parser.add_argument(
        "--json",
        action="store_true",
        help="Emit a structured JSON run report.",
    )
    _ = parser.add_argument(
        "--keep-going",
        action="store_true",
        help="Continue running later gates after a failure.",
    )
    return parser


def _parse_args(
    argv: Sequence[str] | None,
) -> tuple[_Arguments, argparse.ArgumentParser]:
    """Parse CLI arguments and narrow the dynamic argparse namespace."""

    parser = _argument_parser()
    namespace = parser.parse_args(argv)
    return (
        _Arguments(
            gates=cast(list[str], namespace.gates),
            categories=cast(list[str], namespace.category),
            presets=cast(list[str], namespace.preset),
            list_gates=cast(bool, namespace.list),
            list_presets=cast(bool, namespace.list_presets),
            dry_run=cast(bool, namespace.dry_run),
            json=cast(bool, namespace.json),
            keep_going=cast(bool, namespace.keep_going),
        ),
        parser,
    )


def select_gates(
    *,
    names: Sequence[str],
    categories: Sequence[str],
    presets: Sequence[str] = (),
    gates: Sequence[TypeFlowGate] | None = None,
) -> tuple[TypeFlowGate, ...]:
    """Provide the tooling-layer select_gates operation."""
    available = tuple(gates) if gates is not None else default_gates()
    if not names and not categories and not presets:
        return available
    by_name = gate_map(available)
    by_preset = preset_map(gates=available)
    selected: list[TypeFlowGate] = []
    seen: set[str] = set()

    def add_gate(name: str) -> None:
        """Provide the tooling-layer add_gate operation."""
        try:
            gate = by_name[name]
        except KeyError as exc:
            known = ", ".join(sorted(by_name))
            raise ValueError(f"unknown TypeFlow gate '{name}'. Known gates: {known}") from exc
        if gate.name not in seen:
            selected.append(gate)
            seen.add(gate.name)

    def add_category(category: str) -> None:
        """Provide the tooling-layer add_category operation."""
        for gate in available:
            if gate.category == category and gate.name not in seen:
                selected.append(gate)
                seen.add(gate.name)

    for preset_name in presets:
        try:
            preset = by_preset[preset_name]
        except KeyError as exc:
            known = ", ".join(sorted(by_preset))
            raise ValueError(
                f"unknown TypeFlow preset '{preset_name}'. Known presets: {known}"
            ) from exc
        for name in preset.gates:
            add_gate(name)
        for category in preset.categories:
            add_category(category)
    for name in names:
        add_gate(name)
    for category in categories:
        add_category(category)
    return tuple(selected)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI entry point.

    Returns:
        Process exit code.
    """
    args, parser = _parse_args(argv)

    gates = default_gates()
    if args.list_gates:
        _ = list_gates(gates)
        return 0
    if args.list_presets:
        _ = list_presets(default_presets(gates))
        return 0
    try:
        selected = select_gates(
            names=args.gates,
            categories=args.categories,
            presets=args.presets,
            gates=gates,
        )
    except ValueError as exc:
        parser.error(str(exc))
    if args.json:
        return run_gates_json(selected, dry_run=args.dry_run, keep_going=args.keep_going)
    return run_gates(selected, dry_run=args.dry_run, keep_going=args.keep_going)


if __name__ == "__main__":
    raise SystemExit(main())
