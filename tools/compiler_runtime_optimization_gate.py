"""Run the compiler/runtime optimization release gate."""

from __future__ import annotations

import importlib
import subprocess as _subprocess
import sys
import tempfile
from pathlib import Path
from typing import Protocol, cast

from cyc.mir import exception_abi as _exception_abi

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import compiler_gate_cli as _cli
from tools import compiler_gate_combine as _combine
from tools import compiler_gate_policy as _policy
from tools import compiler_gate_primitive_support as _primitive_support
from tools import compiler_gate_primitives as _primitives
from tools import compiler_gate_schema_runtime as _schema_runtime
from tools.compiler_gate_sources import read_gate_source
from tools.compiler_gate_state import CompilerGateState

# Keep the historical patch seam while all execution remains in schema_runtime.
subprocess = _subprocess

__all__: list[str] = [
    "ALLOWED_LEGACY_EXCEPTION_ABI_BOUNDARY_REASONS",
    "DEFAULT_CY_GLOBS",
    "DEFAULT_EXTRA_IR_GUARD_OPTS",
    "MAINLINE_COMPLETION_STATEMENT",
    "REMAINING_MAINLINE_TRACKS",
    "REMAINING_WORK_BANDS",
    "REQUIRED_CENTRALIZED_LEGACY_EXCEPTION_ABI_ELIGIBILITY_APIS",
    "REQUIRED_PRIMITIVE_OPERATOR_OPTIMIZED_RESIDUAL_OPTS",
    "REQUIRED_REMAINING_LEGACY_CALLABLE_ADAPTER_SYMBOLS",
    "REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_FUNCTION_DEFS",
    "REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_IMPORTS",
    "REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_INTERNAL_SYMBOLS",
    "GateCommandResult",
    "build_exception_audit_command",
    "build_fibonacci_command",
    "callable_storage_abi_guard_summary",
    "combine_gate_summary",
    "destructor_policy_guard_summary",
    "external_lifecycle_guard_summary",
    "generated_primitive_registry_summary",
    "main",
    "primitive_conversion_ir_summary",
    "primitive_grounding_lookup_index_summary",
    "primitive_numeric_opcode_fallback_guard_summary",
    "primitive_operator_gate_expected_targets",
    "primitive_operator_mir_grounding_summary",
    "primitive_operator_o0_inline_body_summary",
    "primitive_operator_optimized_residual_summary",
    "primitive_support_guard_summary",
    "run_gate",
]

DEFAULT_CY_GLOBS = _policy.DEFAULT_CY_GLOBS
DEFAULT_EXTRA_IR_GUARD_OPTS = _policy.DEFAULT_EXTRA_IR_GUARD_OPTS
MAINLINE_COMPLETION_STATEMENT = _policy.MAINLINE_COMPLETION_STATEMENT
REMAINING_MAINLINE_TRACKS = _policy.REMAINING_MAINLINE_TRACKS
REMAINING_WORK_BANDS = _policy.REMAINING_WORK_BANDS
REQUIRED_CENTRALIZED_LEGACY_EXCEPTION_ABI_ELIGIBILITY_APIS = (
    _policy.REQUIRED_CENTRALIZED_LEGACY_EXCEPTION_ABI_ELIGIBILITY_APIS
)
REQUIRED_PRIMITIVE_OPERATOR_OPTIMIZED_RESIDUAL_OPTS = (
    _policy.REQUIRED_PRIMITIVE_OPERATOR_OPTIMIZED_RESIDUAL_OPTS
)
REQUIRED_REMAINING_LEGACY_CALLABLE_ADAPTER_SYMBOLS = (
    _policy.REQUIRED_REMAINING_LEGACY_CALLABLE_ADAPTER_SYMBOLS
)
REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_FUNCTION_DEFS = (
    _policy.REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_FUNCTION_DEFS
)
REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_IMPORTS = (
    _policy.REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_IMPORTS
)
REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_INTERNAL_SYMBOLS = (
    _policy.REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_INTERNAL_SYMBOLS
)

GateCommandResult = _schema_runtime.GateCommandResult
_run_command = _schema_runtime._run_command  # pyright: ignore[reportPrivateUsage]  # 保留历史测试 seam
build_exception_audit_command = _schema_runtime.build_exception_audit_command
build_fibonacci_command = _schema_runtime.build_fibonacci_command
combine_gate_summary = _combine.combine_gate_summary
primitive_support_guard_summary = _primitive_support.primitive_support_guard_summary
generated_primitive_registry_summary = _primitive_support.generated_primitive_registry_summary
primitive_grounding_lookup_index_summary = (
    _primitive_support.primitive_grounding_lookup_index_summary
)
primitive_numeric_opcode_fallback_guard_summary = (
    _primitive_support.primitive_numeric_opcode_fallback_guard_summary
)
primitive_conversion_ir_summary = _primitives.primitive_conversion_ir_summary
primitive_operator_gate_expected_targets = _primitives.primitive_operator_gate_expected_targets
primitive_operator_mir_grounding_summary = _primitives.primitive_operator_mir_grounding_summary
primitive_operator_o0_inline_body_summary = _primitives.primitive_operator_o0_inline_body_summary
primitive_operator_optimized_residual_summary = (
    _primitives.primitive_operator_optimized_residual_summary
)
ALLOWED_LEGACY_EXCEPTION_ABI_BOUNDARY_REASONS = (
    _exception_abi.ALLOWED_LEGACY_EXCEPTION_ABI_BOUNDARY_REASONS
)

_CALLABLE_STORAGE_CHILD_ACCESSOR_PATTERN = r"\.children\b|getattr\([^)]*,\s*[\"']children[\"']"


class _CompilerGateStep(Protocol):
    """声明动态 gate step module 的最小执行 contract。"""

    def run(self, _state: CompilerGateState) -> object:
        """执行一步 gate 并返回 JSON-compatible summary。"""
        ...


def _compiler_gate_step_module(name: str) -> _CompilerGateStep:
    """Load one phased guard implementation with explicit module dependencies."""

    return cast(
        _CompilerGateStep,
        cast(object, importlib.import_module(f"tools.compiler_gate_steps.{name}")),
    )


def _run_compiler_gate_step(state: CompilerGateState, name: str) -> object:
    """Run one guard phase against the shared explicit state object."""

    return _compiler_gate_step_module(name).run(state)


def _run_compiler_gate_steps(state: CompilerGateState, names: tuple[str, ...]) -> None:
    """Step 1..N: execute ordered guard phases within the current workspace."""

    for name in names:
        _ = _run_compiler_gate_step(state, name)


def _run_compiler_gate_summary(
    state: CompilerGateState, name: str
) -> dict[str, object]:
    """Return one guard phase with the stable summary shape exposed by the facade."""

    return cast(dict[str, object], _run_compiler_gate_step(state, name))


def _read_gate_source(root: Path, relative_path: str) -> str:  # pyright: ignore[reportUnusedFunction] 兼容结构测试 seam
    """读取 gate 权威源码，并聚合已模块化的 MIR lowering 家族。"""

    return read_gate_source(root, relative_path)


def callable_storage_abi_guard_summary() -> dict[str, object]:
    """Run the callable storage guard in reviewable phases."""

    state = CompilerGateState()
    _run_compiler_gate_steps(
        state,
        (
            "callable_storage_prepare_01",
            "callable_storage_prepare_02",
            "callable_storage_prepare_03",
            "callable_storage_prepare_04",
            "callable_storage_prepare_05",
            "callable_storage_prepare_06",
            "callable_storage_prepare_07",
        ),
    )
    with tempfile.TemporaryDirectory(prefix="cy-callable-storage-abi-") as tmp:
        state.tmp = tmp
        _run_compiler_gate_steps(
            state,
            (
                "callable_storage_workspace_01",
                "callable_storage_workspace_02",
                "callable_storage_workspace_03",
                "callable_storage_workspace_04",
                "callable_storage_workspace_05",
                "callable_storage_workspace_06",
                "callable_storage_workspace_07",
                "callable_storage_workspace_08",
                "callable_storage_workspace_09",
            ),
        )
    _run_compiler_gate_steps(
        state,
        (
            "callable_storage_verify_01",
            "callable_storage_verify_02",
            "callable_storage_verify_03",
            "callable_storage_verify_04",
            "callable_storage_verify_05",
            "callable_storage_verify_06",
            "callable_storage_verify_07",
            "callable_storage_verify_08",
            "callable_storage_verify_09",
            "callable_storage_verify_10",
            "callable_storage_verify_11",
        ),
    )
    return _run_compiler_gate_summary(state, "callable_storage_finish")


def destructor_policy_guard_summary() -> dict[str, object]:
    """Run the destructor policy guard in reviewable phases."""

    state = CompilerGateState()
    _run_compiler_gate_steps(
        state, ("destructor_policy_prepare_01", "destructor_policy_prepare_02")
    )
    with tempfile.TemporaryDirectory(prefix="cy-destructor-policy-") as tmp:
        state.tmp = tmp
        _run_compiler_gate_steps(
            state,
            (
                "destructor_policy_workspace_01",
                "destructor_policy_workspace_02",
                "destructor_policy_workspace_03",
                "destructor_policy_workspace_04",
                "destructor_policy_workspace_05",
                "destructor_policy_workspace_06",
                "destructor_policy_workspace_07",
                "destructor_policy_workspace_08",
            ),
        )
    _run_compiler_gate_steps(state, ())
    return _run_compiler_gate_summary(state, "destructor_policy_finish")


def external_lifecycle_guard_summary(*, root: Path = ROOT) -> dict[str, object]:
    """Run the external lifecycle guard in reviewable phases."""

    state = CompilerGateState(root=root)
    _run_compiler_gate_steps(
        state,
        (
            "external_lifecycle_prepare_01",
            "external_lifecycle_prepare_02",
            "external_lifecycle_prepare_03",
            "external_lifecycle_prepare_04",
            "external_lifecycle_prepare_05",
            "external_lifecycle_prepare_06",
            "external_lifecycle_prepare_07",
            "external_lifecycle_prepare_08",
            "external_lifecycle_prepare_09",
        ),
    )
    with tempfile.TemporaryDirectory(prefix="cy-external-lifecycle-") as tmp:
        state.tmp = tmp
        _run_compiler_gate_steps(
            state,
            (
                "external_lifecycle_workspace_01",
                "external_lifecycle_workspace_02",
                "external_lifecycle_workspace_03",
                "external_lifecycle_workspace_04",
                "external_lifecycle_workspace_05",
                "external_lifecycle_workspace_06",
                "external_lifecycle_workspace_07",
                "external_lifecycle_workspace_08",
            ),
        )
    _run_compiler_gate_steps(state, ())
    return _run_compiler_gate_summary(state, "external_lifecycle_finish")


def run_gate(
    *,
    root: Path,
    runs: int,
    cy_opt: str,
    ir_guard_opt: str,
    extra_ir_guard_opts: list[str],
    max_ratio: float | None,
    cy_globs: list[str],
    cpp_exe: Path | None = None,
) -> dict[str, object]:
    """提供工具层的 run_gate 操作。"""
    with tempfile.TemporaryDirectory(prefix="cy-compiler-runtime-gate-") as tmp:
        tmp_path = Path(tmp)
        exception_summary = tmp_path / "exception_abi.json"
        fibonacci_summary = tmp_path / "fibonacci.json"
        results = [
            _run_command(
                "exception_abi",
                build_exception_audit_command(
                    root=root,
                    summary_path=exception_summary,
                    cy_globs=cy_globs,
                ),
                exception_summary,
                cwd=root,
            ),
            _run_command(
                "fibonacci",
                build_fibonacci_command(
                    root=root,
                    summary_path=fibonacci_summary,
                    runs=runs,
                    cy_opt=cy_opt,
                    ir_guard_opt=ir_guard_opt,
                    extra_ir_guard_opts=extra_ir_guard_opts,
                    max_ratio=max_ratio,
                    cpp_exe=cpp_exe,
                ),
                fibonacci_summary,
                cwd=root,
            ),
            GateCommandResult(
                name="primitive_support",
                command=["internal:primitive_support_guard"],
                returncode=0,
                stdout="",
                stderr="",
                summary=primitive_support_guard_summary(),
            ),
            GateCommandResult(
                name="callable_storage_abi",
                command=["internal:callable_storage_abi_guard"],
                returncode=0,
                stdout="",
                stderr="",
                summary=callable_storage_abi_guard_summary(),
            ),
            GateCommandResult(
                name="destructor_policy",
                command=["internal:destructor_policy_guard"],
                returncode=0,
                stdout="",
                stderr="",
                summary=destructor_policy_guard_summary(),
            ),
        ]
        if (root / "cy").exists():
            results.append(
                GateCommandResult(
                    name="external_lifecycle",
                    command=["internal:external_lifecycle_guard"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=external_lifecycle_guard_summary(root=root),
                )
            )
        return combine_gate_summary(results)


def main() -> int:
    """Run the compiler runtime optimization CLI."""
    return _cli.main()


if __name__ == "__main__":
    raise SystemExit(main())
