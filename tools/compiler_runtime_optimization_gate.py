"""Run the compiler/runtime optimization release gate."""

from __future__ import annotations

import importlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import _compiler_gate_blockers as _blockers
from tools import _compiler_gate_cli as _cli
from tools import _compiler_gate_combine as _combine
from tools import _compiler_gate_evidence as _evidence
from tools import _compiler_gate_policy as _policy
from tools import _compiler_gate_primitive_support as _primitive_support
from tools import _compiler_gate_primitives as _primitives
from tools import _compiler_gate_schema_runtime as _schema_runtime

_CALLABLE_STORAGE_CHILD_ACCESSOR_PATTERN = (
    r"\.children\b|getattr\([^)]*,\s*[\"']children[\"']"
)
_CALL_EXPRESSION_IMPLEMENTATION_FILES: tuple[str, ...] = (
    "call_argument_dispatch.py",
    "call_constructors.py",
    "call_destructor_expressions.py",
    "call_destructor_policy.py",
    "call_destructor_raises.py",
    "call_destructor_receivers.py",
    "call_destructor_statements.py",
    "call_destructor_unwind.py",
    "call_dispatch.py",
    "call_generic_classes.py",
    "call_interface_dispatch.py",
    "call_method_resolution.py",
    "call_target_resolution.py",
)
_EXCEPTION_ANALYSIS_IMPLEMENTATION_FILES: tuple[str, ...] = (
    "exception_body_unwind_analysis.py",
    "exception_catch_binding_analysis.py",
    "exception_catch_body_analysis.py",
    "exception_catch_payload_fields.py",
    "exception_catch_statement_analysis.py",
    "exception_constructor_cleanup.py",
    "exception_effect_summary.py",
    "exception_finally_body_analysis.py",
    "exception_finally_loop_analysis.py",
    "exception_finally_nested_analysis.py",
    "exception_finally_return_analysis.py",
    "exception_finally_shape_analysis.py",
    "exception_finally_unwind_analysis.py",
    "exception_nested_try_unwind_analysis.py",
    "exception_payload_borrow_analysis.py",
    "exception_payload_alias_queries.py",
    "exception_payload_borrow_solver.py",
    "exception_payload_escape_analysis.py",
    "exception_payload_type_analysis.py",
    "exception_raise_unwind_analysis.py",
    "exception_record_queries.py",
    "exception_payload_guard_analyzer.py",
    "exception_record_alias_queries.py",
    "exception_record_base_queries.py",
    "exception_record_flow_analyzer.py",
    "exception_catch_payload_cleanup.py",
    "exception_finally_cleanup_lowering.py",
    "exception_finally_cleanup_regions.py",
    "exception_payload_cleanup.py",
    "exception_raise_callable_context.py",
    "exception_raise_constructor_cleanup.py",
    "exception_raise_dispatch.py",
    "exception_raise_fast_path_primitives.py",
    "exception_raise_object_construction.py",
    "exception_raise_zero_cost_support.py",
    "exception_reraise_transfer.py",
    "exception_statement_unwind_analysis.py",
    "exception_try_catch_lowering.py",
    "exception_try_callable_context.py",
    "exception_try_except_unwind_analysis.py",
    "exception_try_finally_fast_path.py",
    "exception_try_finally_shape_analysis.py",
    "exception_try_finally_unwind_analysis.py",
    "exception_try_orchestration.py",
    "exception_try_shape_analysis.py",
    "exception_unwind_call_analysis.py",
    "exception_unwind_callable_dispatch.py",
    "exception_unwind_target_analysis.py",
    "exception_unwind_traversal.py",
    "exception_zero_cost_call_analysis.py",
    "exception_zero_cost_statement_support.py",
)

for _implementation in (
    _policy,
    _combine,
    _schema_runtime,
    _evidence,
    _blockers,
    _primitives,
    _primitive_support,
):
    for _name, _value in vars(_implementation).items():
        if not _name.startswith("__"):
            globals().setdefault(_name, _value)


def _compiler_gate_step_module(name: str) -> ModuleType:
    """Load one phased guard implementation and expose gate-level helpers."""

    module = importlib.import_module(f"tools._compiler_gate_steps.{name}")
    # Step modules intentionally depend on this stable facade so existing test
    # patches and source-reading helpers remain effective after decomposition.
    for global_name, value in tuple(globals().items()):
        if global_name not in {"run", "state"} and not global_name.startswith("__"):
            setattr(module, global_name, value)
    return module


def _run_compiler_gate_step(state: SimpleNamespace, name: str) -> Any:
    """Run one guard phase against the shared explicit state object."""

    return _compiler_gate_step_module(name).run(state)


def _run_compiler_gate_steps(state: SimpleNamespace, names: tuple[str, ...]) -> None:
    """Step 1..N: execute ordered guard phases within the current workspace."""

    for name in names:
        _run_compiler_gate_step(state, name)


def _read_gate_source(root: Path, relative_path: str) -> str:
    """读取 gate 权威源码，并聚合已模块化的 MIR lowering 家族。"""

    source_path = root / relative_path
    fragments: tuple[Path, ...] = ()
    if relative_path == "cyc/mir/functions.py":
        fragments = tuple(
            path
            for path in sorted(source_path.parent.glob("function_*.py"))
            if path.name
            not in {"function_contract.py", "function_host.py", "function_params.py"}
        )
    elif relative_path == "cyc/mir/exceptions.py":
        fragments = (
            *sorted(source_path.parent.glob("_exception_lowering_*.py")),
            *(
                source_path.parent / filename
                for filename in _EXCEPTION_ANALYSIS_IMPLEMENTATION_FILES
            ),
        )
    elif relative_path == "cyc/hir/semantic_analysis/call_expressions.py":
        fragments = tuple(
            source_path.parent / filename
            for filename in _CALL_EXPRESSION_IMPLEMENTATION_FILES
        )
    elif relative_path == "cyc/mir/expression_constructors.py":
        fragments = tuple(
            sorted(source_path.parent.glob("_constructor_expression_lowering_*.py"))
        )
    elif relative_path == "cyc/codegen/calls.py":
        fragments = tuple(
            path
            for path in sorted(source_path.parent.glob("call_codegen_*.py"))
            if path.name not in {"call_codegen_contracts.py", "call_codegen_host.py"}
        )
    elif relative_path == "cyc/mir/expr_utils.py":
        fragments = tuple(sorted(source_path.parent.glob("_expression_helper_*.py")))
    elif relative_path == "cyc/codegen/vref_tables.py":
        fragments = tuple(
            path
            for path in sorted(source_path.parent.glob("vref_table_codegen_*.py"))
            if path.name
            not in {"vref_table_codegen_contracts.py", "vref_table_codegen_host.py"}
        )
    elif relative_path == "cyc/codegen/container_list.py":
        fragments = tuple(
            path
            for path in sorted(source_path.parent.glob("list_container_*.py"))
            if path.name
            not in {"list_container_contracts.py", "list_container_host.py"}
        )
    elif relative_path == "cyc/mir/variants.py":
        fragments = tuple(sorted(source_path.parent.glob("_variant_lowering_*.py")))
    elif relative_path == "cyc/codegen/container_cleanup.py":
        fragments = tuple(
            path
            for path in sorted(source_path.parent.glob("container_cleanup_*.py"))
            if path.name
            not in {"container_cleanup_contracts.py", "container_cleanup_host.py"}
        )
    elif relative_path == "cyc/codegen/variant.py":
        fragments = tuple(
            path
            for path in sorted(source_path.parent.glob("variant_codegen_*.py"))
            if path.name
            not in {"variant_codegen_contracts.py", "variant_codegen_host.py"}
        )
    elif relative_path == "cyc/codegen/container_utils.py":
        fragments = tuple(
            path
            for path in sorted(source_path.parent.glob("container_runtime_*.py"))
            if path.name
            not in {"container_runtime_contracts.py", "container_runtime_host.py"}
        )
    elif relative_path == "cyc/mir/expressions.py":
        fragments = tuple(sorted(source_path.parent.glob("_expression_lowering_*.py")))
    elif relative_path == "cyc/codegen/types.py":
        fragments = tuple(
            path
            for path in sorted(source_path.parent.glob("llvm_type_*.py"))
            if path.name != "llvm_type_contracts.py"
        )
    elif relative_path == "cyc/mir/cleanup.py":
        fragments = tuple(
            path
            for path in sorted(source_path.parent.glob("cleanup_*.py"))
            if path.name != "cleanup_contract.py"
        )
    elif relative_path == "cyc/codegen/vref_wrappers.py":
        fragments = tuple(
            path
            for path in sorted(source_path.parent.glob("vref_wrapper_codegen_*.py"))
            if path.name
            not in {"vref_wrapper_codegen_contracts.py", "vref_wrapper_codegen_host.py"}
        )
    elif relative_path == "cyc/mir/call_attr.py":
        fragments = tuple(
            sorted(source_path.parent.glob("attribute_call_*.py"))
        )
    elif relative_path == "cyc/codegen/memory.py":
        fragments = tuple(sorted(source_path.parent.glob("memory_*.py")))
    return "\n".join(
        path.read_text(encoding="utf-8") for path in (source_path, *fragments)
    )


def callable_storage_abi_guard_summary() -> dict[str, Any]:
    """Run the callable storage guard in reviewable phases."""

    state = SimpleNamespace()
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
    return _run_compiler_gate_step(state, "callable_storage_finish")


def destructor_policy_guard_summary() -> dict[str, Any]:
    """Run the destructor policy guard in reviewable phases."""

    state = SimpleNamespace()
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
    return _run_compiler_gate_step(state, "destructor_policy_finish")


def _llvm_function_ir(ir: str, name: str) -> str:
    start = 0
    while True:
        define_start = ir.find("define ", start)
        if define_start == -1:
            return ""
        line_end = ir.find("\n", define_start)
        if line_end == -1:
            line_end = len(ir)
        header = ir[define_start:line_end]
        if f'@"{name}"' in header or f"@{name}" in header:
            next_define = ir.find("\ndefine ", line_end)
            return (
                ir[define_start:] if next_define == -1 else ir[define_start:next_define]
            )
        start = line_end + 1


def _llvm_ir_has_call(ir: str, return_type: str, name: str) -> bool:
    return f'call {return_type} @"{name}"' in ir or f"call {return_type} @{name}" in ir


def _llvm_ir_has_invoke(ir: str, return_type: str, name: str) -> bool:
    return (
        f'invoke {return_type} @"{name}"' in ir or f"invoke {return_type} @{name}" in ir
    )


def _llvm_function_has_no_arg_signature(
    function_ir: str, return_type: str, name: str
) -> bool:
    if not function_ir:
        return False
    header = function_ir.splitlines()[0]
    return (
        f'define {return_type} @"{name}"()' in header
        or f"define {return_type} @{name}()" in header
    )


def _llvm_ir_has_no_legacy_state(*irs: str) -> bool:
    return all("__cy_legacy_exc_state" not in ir for ir in irs)


def _llvm_ir_has_no_call_exc_flag(*irs: str) -> bool:
    return all("call_exc_flag" not in ir for ir in irs)


def external_lifecycle_guard_summary(*, root: Path = ROOT) -> dict[str, Any]:
    """Run the external lifecycle guard in reviewable phases."""

    state = SimpleNamespace(root=root)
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
    return _run_compiler_gate_step(state, "external_lifecycle_finish")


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
) -> dict[str, Any]:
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
    """Run the CLI while preserving facade-level patches and constants."""

    for name, value in tuple(globals().items()):
        if name != "main" and not name.startswith("__"):
            setattr(_cli, name, value)
    return _cli.main()


if __name__ == "__main__":
    raise SystemExit(main())
