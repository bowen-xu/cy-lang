"""Stage implementation for a compiler gate."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from tools.compiler_gate_probe_contract import llvm_function_ir as _llvm_function_ir
from tools.compiler_gate_probe_contract import (
    llvm_reachable_cleanup_ir as _llvm_reachable_cleanup_ir,
)

__all__: list[str] = []


class _ExternalLifecyclePrepareState(Protocol):
    """Declare the source code, compile callback, and lifecycle IR evidence for this stage."""

    root: Path
    compile_file: Callable[..., str]
    dependency_module_global_source: str
    dependency_module_global_rollback_source: str
    dependency_module_global_container_fini_source: str
    dependency_module_global_container_rollback_source: str
    dependency_module_global_dict_list_fini_source: str
    dependency_module_global_dict_list_rollback_source: str
    dependency_module_global_variant_list_fini_source: str
    dependency_module_global_variant_list_rollback_source: str
    dependency_module_global_array_list_fini_source: str
    dependency_module_global_array_list_rollback_source: str
    dependency_module_global_tuple_set_fini_source: str
    dependency_module_global_tuple_set_rollback_source: str
    errors: list[str]
    fill_tuple_dict_list_ir_checks: Callable[..., None]
    fill_tuple_dict_list_parameter_ir_checks: Callable[..., None]
    fill_array_ir_checks: Callable[..., None]
    fill_array_parameter_ir_checks: Callable[..., None]
    fill_variant_parameter_ir_checks: Callable[..., None]
    fill_variant_list_parameter_ir_checks: Callable[..., None]
    fill_variant_list_ir_checks: Callable[..., None]
    fill_parameter_ir_checks: Callable[..., None]
    compile_dependency_module_global_lifecycle: Callable[..., tuple[str, str, str]]
    compile_dependency_module_global_rollback: Callable[..., tuple[str, str]]
    compile_dependency_module_global_container_lifecycle: Callable[..., tuple[str, str, str]]
    compile_dependency_module_global_container_rollback: Callable[..., tuple[str, str]]
    compile_dependency_module_global_dict_list_lifecycle: Callable[..., tuple[str, str, str]]
    compile_dependency_module_global_dict_list_rollback: Callable[..., tuple[str, str]]
    compile_dependency_module_global_variant_list_lifecycle: Callable[..., tuple[str, str, str]]
    compile_dependency_module_global_variant_list_rollback: Callable[..., tuple[str, str]]
    compile_dependency_module_global_array_list_lifecycle: Callable[..., tuple[str, str, str]]
    compile_dependency_module_global_array_list_rollback: Callable[..., tuple[str, str]]
    compile_dependency_module_global_tuple_set_lifecycle: Callable[..., tuple[str, str, str]]
    compile_dependency_module_global_tuple_set_rollback: Callable[..., tuple[str, str]]


def run(state: _ExternalLifecyclePrepareState) -> object:
    """Execute the current gate stage.

    Args:
        state: Shared gate stage state.

    Returns:
        Updated gate state.
    """

    def fill_tuple_dict_list_ir_checks(ir: str, scope_ir: str, target: dict[str, bool]) -> None:
        """Provide the tooling-layer fill_tuple_dict_list_ir_checks operation."""
        target["has_scope_function"] = bool(scope_ir)
        target["has_external_tuple_dict_list_make_declaration"] = (
            'declare {i8*} @"dep__make_tuple_dict_list"' in ir
        )
        target["has_external_destructor_declaration"] = 'declare void @"dep__Box____del__"' in ir
        target["has_external_global_declaration"] = '@"dep__released" = external global i64' in ir
        target["does_not_define_external_tuple_dict_list_make"] = (
            'define {i8*} @"dep__make_tuple_dict_list"' not in ir
        )
        target["does_not_define_external_destructor"] = 'define void @"dep__Box____del__"' not in ir
        target["scope_frees_inner_dict"] = 'call void @"cy_dict_free"' in scope_ir
        target["module_ir_calls_external_destructor"] = (
            'call void @"dep__Box____del__"' in ir
            or 'invoke void @"dep__Box____del__"' in ir
        )
        target["module_ir_frees_inner_list"] = 'call void @"cy_list_free"' in ir

    state.fill_tuple_dict_list_ir_checks = fill_tuple_dict_list_ir_checks

    def fill_tuple_dict_list_parameter_ir_checks(
        ir: str, consume_ir: str, main_ir: str, target: dict[str, bool]
    ) -> None:
        """Provide the tooling-layer fill_tuple_dict_list_parameter_ir_checks operation."""
        target["has_consume_function"] = bool(consume_ir)
        target["has_external_tuple_dict_list_make_declaration"] = (
            'declare {i8*} @"dep__make_tuple_dict_list"' in ir
        )
        target["has_external_destructor_declaration"] = 'declare void @"dep__Box____del__"' in ir
        target["has_external_global_declaration"] = '@"dep__released" = external global i64' in ir
        target["does_not_define_external_tuple_dict_list_make"] = (
            'define {i8*} @"dep__make_tuple_dict_list"' not in ir
        )
        target["does_not_define_external_destructor"] = 'define void @"dep__Box____del__"' not in ir
        target["consume_frees_inner_dict"] = 'call void @"cy_dict_free"' in consume_ir
        target["module_ir_calls_external_destructor"] = (
            'call void @"dep__Box____del__"' in ir
            or 'invoke void @"dep__Box____del__"' in ir
        )
        target["module_ir_frees_inner_list"] = 'call void @"cy_list_free"' in ir
        target["caller_has_no_call_exception_cleanup"] = "call_exception_cleanup" not in main_ir

    state.fill_tuple_dict_list_parameter_ir_checks = fill_tuple_dict_list_parameter_ir_checks

    def fill_array_ir_checks(ir: str, scope_ir: str, target: dict[str, bool]) -> None:
        """Provide the tooling-layer fill_array_ir_checks operation."""
        target["has_scope_function"] = bool(scope_ir)
        target["has_external_array_make_declaration"] = 'declare [1 x i8*] @"dep__make_array"' in ir
        target["has_external_destructor_declaration"] = 'declare void @"dep__Box____del__"' in ir
        target["has_external_global_declaration"] = '@"dep__released" = external global i64' in ir
        target["does_not_define_external_array_make"] = (
            'define [1 x i8*] @"dep__make_array"' not in ir
        )
        target["does_not_define_external_destructor"] = 'define void @"dep__Box____del__"' not in ir
        target["scope_frees_inner_list"] = 'call void @"cy_list_free"' in _llvm_reachable_cleanup_ir(ir, scope_ir)
        target["module_ir_calls_external_destructor"] = (
            'call void @"dep__Box____del__"' in ir
            or 'invoke void @"dep__Box____del__"' in ir
        )

    state.fill_array_ir_checks = fill_array_ir_checks

    def fill_array_parameter_ir_checks(
        ir: str, consume_ir: str, main_ir: str, target: dict[str, bool]
    ) -> None:
        """Provide the tooling-layer fill_array_parameter_ir_checks operation."""
        target["has_consume_function"] = bool(consume_ir)
        target["has_external_array_make_declaration"] = 'declare [1 x i8*] @"dep__make_array"' in ir
        target["has_external_destructor_declaration"] = 'declare void @"dep__Box____del__"' in ir
        target["has_external_global_declaration"] = '@"dep__released" = external global i64' in ir
        target["does_not_define_external_array_make"] = (
            'define [1 x i8*] @"dep__make_array"' not in ir
        )
        target["does_not_define_external_destructor"] = 'define void @"dep__Box____del__"' not in ir
        target["consume_frees_inner_list"] = 'call void @"cy_list_free"' in _llvm_reachable_cleanup_ir(ir, consume_ir)
        target["module_ir_calls_external_destructor"] = (
            'call void @"dep__Box____del__"' in ir
            or 'invoke void @"dep__Box____del__"' in ir
        )
        target["caller_has_no_call_exception_cleanup"] = "call_exception_cleanup" not in main_ir

    state.fill_array_parameter_ir_checks = fill_array_parameter_ir_checks

    def fill_variant_parameter_ir_checks(
        ir: str, consume_ir: str, main_ir: str, target: dict[str, bool]
    ) -> None:
        """Provide the tooling-layer fill_variant_parameter_ir_checks operation."""
        target["has_consume_function"] = bool(consume_ir)
        target["has_external_variant_make_declaration"] = (
            'declare {i64, [8 x i8]} @"dep__make_variant"' in ir
        )
        target["has_external_destructor_declaration"] = 'declare void @"dep__Box____del__"' in ir
        target["has_external_global_declaration"] = '@"dep__released" = external global i64' in ir
        target["does_not_define_external_variant_make"] = (
            'define {i64, [8 x i8]} @"dep__make_variant"' not in ir
        )
        target["does_not_define_external_destructor"] = 'define void @"dep__Box____del__"' not in ir
        target["consume_calls_external_destructor"] = (
            'call void @"dep__Box____del__"' in consume_ir
            or 'invoke void @"dep__Box____del__"' in consume_ir
        )
        target["caller_has_no_call_exception_cleanup"] = "call_exception_cleanup" not in main_ir

    state.fill_variant_parameter_ir_checks = fill_variant_parameter_ir_checks

    def fill_variant_list_parameter_ir_checks(
        ir: str, consume_ir: str, main_ir: str, target: dict[str, bool]
    ) -> None:
        """Provide the tooling-layer fill_variant_list_parameter_ir_checks operation."""
        target["has_consume_function"] = bool(consume_ir)
        target["has_external_variant_list_make_declaration"] = (
            'declare {i64, [8 x i8]} @"dep__make_variant_list"' in ir
        )
        target["has_external_destructor_declaration"] = 'declare void @"dep__Box____del__"' in ir
        target["has_external_global_declaration"] = '@"dep__released" = external global i64' in ir
        target["does_not_define_external_variant_list_make"] = (
            'define {i64, [8 x i8]} @"dep__make_variant_list"' not in ir
        )
        target["does_not_define_external_destructor"] = 'define void @"dep__Box____del__"' not in ir
        target["consume_frees_inner_list"] = 'call void @"cy_list_free"' in consume_ir
        target["caller_has_no_call_exception_cleanup"] = "call_exception_cleanup" not in main_ir

    state.fill_variant_list_parameter_ir_checks = fill_variant_list_parameter_ir_checks

    def fill_variant_list_ir_checks(ir: str, scope_ir: str, target: dict[str, bool]) -> None:
        """Provide the tooling-layer fill_variant_list_ir_checks operation."""
        target["has_scope_function"] = bool(scope_ir)
        target["has_external_variant_list_make_declaration"] = (
            'declare {i64, [8 x i8]} @"dep__make_variant_list"' in ir
        )
        target["has_external_destructor_declaration"] = 'declare void @"dep__Box____del__"' in ir
        target["has_external_global_declaration"] = '@"dep__released" = external global i64' in ir
        target["does_not_define_external_variant_list_make"] = (
            'define {i64, [8 x i8]} @"dep__make_variant_list"' not in ir
        )
        target["does_not_define_external_destructor"] = 'define void @"dep__Box____del__"' not in ir
        target["scope_frees_inner_list"] = 'call void @"cy_list_free"' in scope_ir

    state.fill_variant_list_ir_checks = fill_variant_list_ir_checks

    def fill_parameter_ir_checks(
        ir: str, consume_ir: str, main_ir: str, target: dict[str, bool]
    ) -> None:
        """Provide the tooling-layer fill_parameter_ir_checks operation."""
        target["has_consume_function"] = bool(consume_ir)
        target["has_external_make_declaration"] = 'declare i8* @"dep__make_nested"' in ir
        target["has_external_destructor_declaration"] = 'declare void @"dep__Box____del__"' in ir
        target["has_external_global_declaration"] = '@"dep__released" = external global i64' in ir
        target["does_not_define_external_make"] = 'define i8* @"dep__make_nested"' not in ir
        target["does_not_define_external_destructor"] = 'define void @"dep__Box____del__"' not in ir
        target["consume_uses_nested_dict_dtor"] = "__cy_dict_dtor_" in consume_ir
        target["consume_frees_outer_list"] = 'call void @"cy_list_free"' in consume_ir
        target["module_ir_calls_external_destructor"] = (
            'call void @"dep__Box____del__"' in ir
            or 'invoke void @"dep__Box____del__"' in ir
        )
        target["module_ir_frees_inner_dict"] = 'call void @"cy_dict_free"' in ir
        target["caller_has_no_call_exception_cleanup"] = "call_exception_cleanup" not in main_ir

    state.fill_parameter_ir_checks = fill_parameter_ir_checks

    def compile_dependency_module_global_lifecycle(
        case_dir: Path,
    ) -> tuple[str, str, str]:
        """Provide the tooling-layer compile_dependency_module_global_lifecycle operation."""
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "dep.cy"
        _ = path.write_text(state.dependency_module_global_source, encoding="utf-8")
        ir = state.compile_file(
            str(path),
            search_paths=[str(case_dir), str(state.root)],
            compiled={},
            opt_level=0,
        )
        return (
            ir,
            _llvm_function_ir(ir, "__cy_module_init"),
            _llvm_function_ir(ir, "__cy_module_fini"),
        )

    state.compile_dependency_module_global_lifecycle = compile_dependency_module_global_lifecycle

    def compile_dependency_module_global_rollback(case_dir: Path) -> tuple[str, str]:
        """Provide the tooling-layer compile_dependency_module_global_rollback operation."""
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "dep.cy"
        _ = path.write_text(state.dependency_module_global_rollback_source, encoding="utf-8")
        ir = state.compile_file(
            str(path),
            search_paths=[str(case_dir), str(state.root)],
            compiled={},
            opt_level=0,
        )
        return (ir, _llvm_function_ir(ir, "__cy_module_init"))

    state.compile_dependency_module_global_rollback = compile_dependency_module_global_rollback

    def compile_dependency_module_global_container_lifecycle(
        case_dir: Path,
    ) -> tuple[str, str, str]:
        """Provide the tooling-layer compile_dependency_module_global_container_lifecycle operation."""
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "dep.cy"
        _ = path.write_text(state.dependency_module_global_container_fini_source, encoding="utf-8")
        ir = state.compile_file(
            str(path),
            search_paths=[str(case_dir), str(state.root)],
            compiled={},
            opt_level=0,
        )
        return (
            ir,
            _llvm_function_ir(ir, "__cy_module_init"),
            _llvm_function_ir(ir, "__cy_module_fini"),
        )

    state.compile_dependency_module_global_container_lifecycle = (
        compile_dependency_module_global_container_lifecycle
    )

    def compile_dependency_module_global_container_rollback(
        case_dir: Path,
    ) -> tuple[str, str]:
        """Provide the tooling-layer compile_dependency_module_global_container_rollback operation."""
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "dep.cy"
        _ = path.write_text(
            state.dependency_module_global_container_rollback_source, encoding="utf-8"
        )
        ir = state.compile_file(
            str(path),
            search_paths=[str(case_dir), str(state.root)],
            compiled={},
            opt_level=0,
        )
        return (ir, _llvm_function_ir(ir, "__cy_module_init"))

    state.compile_dependency_module_global_container_rollback = (
        compile_dependency_module_global_container_rollback
    )

    def compile_dependency_module_global_dict_list_lifecycle(
        case_dir: Path,
    ) -> tuple[str, str, str]:
        """Provide the tooling-layer compile_dependency_module_global_dict_list_lifecycle operation."""
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "dep.cy"
        _ = path.write_text(state.dependency_module_global_dict_list_fini_source, encoding="utf-8")
        ir = state.compile_file(
            str(path),
            search_paths=[str(case_dir), str(state.root)],
            compiled={},
            opt_level=0,
        )
        return (
            ir,
            _llvm_function_ir(ir, "__cy_module_init"),
            _llvm_function_ir(ir, "__cy_module_fini"),
        )

    state.compile_dependency_module_global_dict_list_lifecycle = (
        compile_dependency_module_global_dict_list_lifecycle
    )

    def compile_dependency_module_global_dict_list_rollback(
        case_dir: Path,
    ) -> tuple[str, str]:
        """Provide the tooling-layer compile_dependency_module_global_dict_list_rollback operation."""
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "dep.cy"
        _ = path.write_text(
            state.dependency_module_global_dict_list_rollback_source, encoding="utf-8"
        )
        ir = state.compile_file(
            str(path),
            search_paths=[str(case_dir), str(state.root)],
            compiled={},
            opt_level=0,
        )
        return (ir, _llvm_function_ir(ir, "__cy_module_init"))

    state.compile_dependency_module_global_dict_list_rollback = (
        compile_dependency_module_global_dict_list_rollback
    )

    def compile_dependency_module_global_variant_list_lifecycle(
        case_dir: Path,
    ) -> tuple[str, str, str]:
        """Provide the tooling-layer compile_dependency_module_global_variant_list_lifecycle operation."""
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "dep.cy"
        _ = path.write_text(
            state.dependency_module_global_variant_list_fini_source, encoding="utf-8"
        )
        ir = state.compile_file(
            str(path),
            search_paths=[str(case_dir), str(state.root)],
            compiled={},
            opt_level=0,
        )
        return (
            ir,
            _llvm_function_ir(ir, "__cy_module_init"),
            _llvm_function_ir(ir, "__cy_module_fini"),
        )

    state.compile_dependency_module_global_variant_list_lifecycle = (
        compile_dependency_module_global_variant_list_lifecycle
    )

    def compile_dependency_module_global_variant_list_rollback(
        case_dir: Path,
    ) -> tuple[str, str]:
        """Provide the tooling-layer compile_dependency_module_global_variant_list_rollback operation."""
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "dep.cy"
        _ = path.write_text(
            state.dependency_module_global_variant_list_rollback_source,
            encoding="utf-8",
        )
        ir = state.compile_file(
            str(path),
            search_paths=[str(case_dir), str(state.root)],
            compiled={},
            opt_level=0,
        )
        return (ir, _llvm_function_ir(ir, "__cy_module_init"))

    state.compile_dependency_module_global_variant_list_rollback = (
        compile_dependency_module_global_variant_list_rollback
    )

    def compile_dependency_module_global_array_list_lifecycle(
        case_dir: Path,
    ) -> tuple[str, str, str]:
        """Provide the tooling-layer compile_dependency_module_global_array_list_lifecycle operation."""
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "dep.cy"
        _ = path.write_text(state.dependency_module_global_array_list_fini_source, encoding="utf-8")
        ir = state.compile_file(
            str(path),
            search_paths=[str(case_dir), str(state.root)],
            compiled={},
            opt_level=0,
        )
        return (
            ir,
            _llvm_function_ir(ir, "__cy_module_init"),
            _llvm_function_ir(ir, "__cy_module_fini"),
        )

    state.compile_dependency_module_global_array_list_lifecycle = (
        compile_dependency_module_global_array_list_lifecycle
    )

    def compile_dependency_module_global_array_list_rollback(
        case_dir: Path,
    ) -> tuple[str, str]:
        """Provide the tooling-layer compile_dependency_module_global_array_list_rollback operation."""
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "dep.cy"
        _ = path.write_text(
            state.dependency_module_global_array_list_rollback_source, encoding="utf-8"
        )
        ir = state.compile_file(
            str(path),
            search_paths=[str(case_dir), str(state.root)],
            compiled={},
            opt_level=0,
        )
        return (ir, _llvm_function_ir(ir, "__cy_module_init"))

    state.compile_dependency_module_global_array_list_rollback = (
        compile_dependency_module_global_array_list_rollback
    )

    def compile_dependency_module_global_tuple_set_lifecycle(
        case_dir: Path,
    ) -> tuple[str, str, str]:
        """Provide the tooling-layer compile_dependency_module_global_tuple_set_lifecycle operation."""
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "dep.cy"
        _ = path.write_text(state.dependency_module_global_tuple_set_fini_source, encoding="utf-8")
        ir = state.compile_file(
            str(path),
            search_paths=[str(case_dir), str(state.root)],
            compiled={},
            opt_level=0,
        )
        return (
            ir,
            _llvm_function_ir(ir, "__cy_module_init"),
            _llvm_function_ir(ir, "__cy_module_fini"),
        )

    state.compile_dependency_module_global_tuple_set_lifecycle = (
        compile_dependency_module_global_tuple_set_lifecycle
    )

    def compile_dependency_module_global_tuple_set_rollback(
        case_dir: Path,
    ) -> tuple[str, str]:
        """Provide the tooling-layer compile_dependency_module_global_tuple_set_rollback operation."""
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "dep.cy"
        _ = path.write_text(
            state.dependency_module_global_tuple_set_rollback_source, encoding="utf-8"
        )
        ir = state.compile_file(
            str(path),
            search_paths=[str(case_dir), str(state.root)],
            compiled={},
            opt_level=0,
        )
        return (ir, _llvm_function_ir(ir, "__cy_module_init"))

    state.compile_dependency_module_global_tuple_set_rollback = (
        compile_dependency_module_global_tuple_set_rollback
    )
