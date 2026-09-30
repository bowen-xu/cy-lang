"""编译器 gate 的一个阶段实现。"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Protocol

from tools.compiler_gate_probe_contract import llvm_function_ir as _llvm_function_ir

__all__: list[str] = []


class _WriteCase(Protocol):
    """描述 external lifecycle fixture 写入能力。"""

    def __call__(self, case_dir: Path, source: str, *, dependency: str = "") -> Path: ...


class _RunExecutable(Protocol):
    """描述 external lifecycle 可执行文件探针能力。"""

    def __call__(
        self,
        case_dir: Path,
        source: str,
        *,
        dependency: str = "",
        allow_stderr: bool = False,
    ) -> int | None: ...


class _CompileFile(Protocol):
    """描述 external lifecycle 的窄编译入口。"""

    def __call__(
        self,
        filepath: str,
        *,
        search_paths: list[str],
        compiled: dict[str, object],
        opt_level: str | int | None = 0,
        externalize_imported_dependencies: bool = False,
    ) -> str: ...


class _IrChecks(Protocol):
    """描述两段 IR 检查回调。"""

    def __call__(self, ir: str, scope_ir: str, target: dict[str, bool]) -> None: ...


class _ParameterIrChecks(Protocol):
    """描述带 consume/main 函数的 IR 检查回调。"""

    def __call__(
        self, ir: str, consume_ir: str, main_ir: str, target: dict[str, bool]
    ) -> None: ...


class _CompileExternalized(Protocol):
    """描述 externalized 模块编译回调。"""

    def __call__(
        self, case_dir: Path, source: str, function_name: str = "scope"
    ) -> tuple[str, str]: ...


class _ExternalLifecyclePrepareState(Protocol):
    """声明 external lifecycle prepare-07 阶段使用的窄 state 能力。"""

    root: Path
    checks: dict[str, bool]
    errors: list[str]
    dependency_source: str
    collect_external_origin_source: str
    type_support_source: str
    variant_member_support_source: str
    runtime_container_element_source: str
    lower_module_source: str
    generate_source: str
    class_dtor_source: str
    external_dtor_source: str
    compile_file: _CompileFile
    write_case: _WriteCase
    run_executable: _RunExecutable
    compile_externalized: _CompileExternalized
    fill_common_ir_checks: _IrChecks
    fill_dict_list_ir_checks: _IrChecks
    fill_dict_list_parameter_ir_checks: _ParameterIrChecks
    fill_list_tuple_parameter_ir_checks: _ParameterIrChecks
    fill_list_tuple_ir_checks: _IrChecks
    fill_dict_variant_list_ir_checks: _IrChecks
    fill_dict_variant_list_parameter_ir_checks: _ParameterIrChecks
    fill_tuple_set_ir_checks: _IrChecks
    fill_tuple_set_parameter_ir_checks: _ParameterIrChecks
    dependency_module_global_variant_list_rollback_ir_checks: dict[str, bool]
    dependency_module_global_array_list_lifecycle_ir_checks: dict[str, bool]
    dependency_module_global_array_list_rollback_ir_checks: dict[str, bool]
    dependency_module_global_tuple_set_lifecycle_ir_checks: dict[str, bool]
    dependency_module_global_tuple_set_rollback_ir_checks: dict[str, bool]
    dependency_module_global_tuple_dict_list_lifecycle_ir_checks: dict[str, bool]
    dependency_module_global_tuple_dict_list_rollback_ir_checks: dict[str, bool]


def run(state: _ExternalLifecyclePrepareState) -> object:
    """执行当前 gate 阶段。

    Args:
        state: gate 阶段共享状态。

    Returns:
        更新后的 gate 状态。"""
    state.dependency_module_global_variant_list_rollback_ir_checks = {
        "has_module_init": False,
        "init_has_clean_signature": False,
        "init_has_personality": False,
        "init_invokes_throwing_constructor": False,
        "init_has_cleanup_landing": False,
        "init_cleanup_checks_active_member": False,
        "init_cleanup_calls_element_destructor": False,
        "init_cleanup_frees_active_list": False,
        "init_resumes_on_unwind": False,
    }
    state.dependency_module_global_array_list_lifecycle_ir_checks = {
        "has_module_init": False,
        "has_module_fini": False,
        "init_has_clean_signature": False,
        "fini_has_clean_signature": False,
        "fini_calls_element_destructor": False,
        "fini_frees_inner_list": False,
    }
    state.dependency_module_global_array_list_rollback_ir_checks = {
        "has_module_init": False,
        "init_has_clean_signature": False,
        "init_has_personality": False,
        "init_invokes_throwing_constructor": False,
        "init_has_cleanup_landing": False,
        "init_cleanup_calls_element_destructor": False,
        "init_cleanup_frees_inner_list": False,
        "init_resumes_on_unwind": False,
    }
    state.dependency_module_global_tuple_set_lifecycle_ir_checks = {
        "has_module_init": False,
        "has_module_fini": False,
        "init_has_clean_signature": False,
        "fini_has_clean_signature": False,
        "fini_frees_inner_set": False,
        "module_ir_calls_element_destructor": False,
    }
    state.dependency_module_global_tuple_set_rollback_ir_checks = {
        "has_module_init": False,
        "init_has_clean_signature": False,
        "init_has_personality": False,
        "init_invokes_throwing_constructor": False,
        "init_has_cleanup_landing": False,
        "init_cleanup_frees_inner_set": False,
        "init_resumes_on_unwind": False,
        "module_ir_calls_element_destructor": False,
    }
    state.dependency_module_global_tuple_dict_list_lifecycle_ir_checks = {
        "has_module_init": False,
        "has_module_fini": False,
        "init_has_clean_signature": False,
        "fini_has_clean_signature": False,
        "fini_frees_outer_dict": False,
        "module_ir_calls_element_destructor": False,
        "module_ir_frees_inner_list": False,
    }
    state.dependency_module_global_tuple_dict_list_rollback_ir_checks = {
        "has_module_init": False,
        "init_has_clean_signature": False,
        "init_has_personality": False,
        "init_invokes_throwing_constructor": False,
        "init_has_cleanup_landing": False,
        "init_cleanup_frees_outer_dict": False,
        "init_resumes_on_unwind": False,
        "module_ir_calls_element_destructor": False,
        "module_ir_frees_inner_list": False,
    }
    state.errors = []
    state.checks["external_dependency_value_type_origin_is_runtime_container_only"] = (
        "in_runtime_container" in state.collect_external_origin_source
        and "origins.setdefault(typ.name, origin_module)"
        in state.collect_external_origin_source
        and (
            "collect_type(typ.inner, origin_module=origin_module, "
            + "in_runtime_container=in_runtime_container)"
            in state.collect_external_origin_source
        )
        and (
            "collect_type(typ.inner, origin_module=origin_module, in_runtime_container=True)"
            in state.collect_external_origin_source
        )
        and (
            "collect_type(typ.key, origin_module=origin_module, in_runtime_container=True)"
            in state.collect_external_origin_source
        )
        and (
            "collect_type(typ.value, origin_module=origin_module, in_runtime_container=True)"
            in state.collect_external_origin_source
        )
    )
    state.checks[
        "external_dependency_value_type_fast_path_is_container_element_only"
    ] = (
        "_external_dependency_value_type_names" not in state.type_support_source
        and "_external_dependency_value_type_names"
        not in state.variant_member_support_source
        and (
            "_external_dependency_value_type_names"
            in state.runtime_container_element_source
        )
    )
    state.checks["external_dependency_value_type_origin_reaches_codegen_cleanup"] = (
        (
            "external_dependency_value_type_origins=tuple(sorted(self._external_depende"
            + "ncy_value_type_origins.items()))"
        )
        in state.lower_module_source
        and "self._external_dependency_value_type_origins = dict("
        in state.generate_source
        and ("_external_dependency_value_type_origins" in state.class_dtor_source)
        and ("dep__Box____del__" not in state.external_dtor_source)
        and (
            'symbol = f"{origin}__{class_name}____del__"' in state.external_dtor_source
        )
    )

    def write_case(
        case_dir: Path, source: str, *, dependency: str = state.dependency_source
    ) -> Path:
        """提供工具层的 write_case 操作。"""
        case_dir.mkdir(parents=True, exist_ok=True)
        _ = (case_dir / "dep.cy").write_text(dependency, encoding="utf-8")
        path = case_dir / "case.cy"
        _ = path.write_text(source, encoding="utf-8")
        return path

    state.write_case = write_case

    def run_executable(
        case_dir: Path,
        source: str,
        *,
        dependency: str = state.dependency_source,
        allow_stderr: bool = False,
    ) -> int | None:
        """提供工具层的 run_executable 操作。"""
        path = state.write_case(case_dir, source, dependency=dependency)
        output = case_dir / "case"
        build_result = subprocess.run(
            [
                str(state.root / "cy"),
                "build",
                "-O0",
                "--dependency-source-imports",
                str(path),
                "-o",
                str(output),
            ],
            cwd=state.root,
            capture_output=True,
            text=True,
            check=False,
        )
        if build_result.returncode != 0:
            state.errors.append(
                f"external lifecycle build failed: {build_result.stderr.strip()}"
            )
            return None
        run_result = subprocess.run(
            [str(output)], cwd=state.root, capture_output=True, text=True, check=False
        )
        if run_result.stderr and (not allow_stderr):
            state.errors.append(
                f"external lifecycle executable stderr: {run_result.stderr.strip()}"
            )
        return run_result.returncode

    state.run_executable = run_executable

    def compile_externalized(
        case_dir: Path, source: str, function_name: str = "scope"
    ) -> tuple[str, str]:
        """提供工具层的 compile_externalized 操作。"""
        path = state.write_case(case_dir, source)
        ir = state.compile_file(
            str(path),
            search_paths=[str(case_dir), str(state.root)],
            compiled={},
            opt_level=0,
            externalize_imported_dependencies=True,
        )
        return (ir, _llvm_function_ir(ir, function_name))

    state.compile_externalized = compile_externalized

    def fill_common_ir_checks(ir: str, scope_ir: str, target: dict[str, bool]) -> None:
        """提供工具层的 fill_common_ir_checks 操作。"""
        target["has_scope_function"] = bool(scope_ir)
        target["has_external_make_declaration"] = (
            'declare i8* @"dep__make_nested"' in ir
        )
        target["has_external_destructor_declaration"] = (
            'declare void @"dep__Box____del__"' in ir
        )
        target["has_external_global_declaration"] = (
            '@"dep__released" = external global i64' in ir
        )
        target["does_not_define_external_make"] = (
            'define i8* @"dep__make_nested"' not in ir
        )
        target["does_not_define_external_destructor"] = (
            'define void @"dep__Box____del__"' not in ir
        )
        target["scope_uses_nested_dict_dtor"] = "__cy_dict_dtor_" in scope_ir
        target["scope_frees_outer_list"] = 'call void @"cy_list_free"' in scope_ir
        target["module_ir_calls_external_destructor"] = (
            'call void @"dep__Box____del__"' in ir
        )
        target["module_ir_frees_inner_dict"] = 'call void @"cy_dict_free"' in ir

    state.fill_common_ir_checks = fill_common_ir_checks

    def fill_dict_list_ir_checks(
        ir: str, scope_ir: str, target: dict[str, bool]
    ) -> None:
        """提供工具层的 fill_dict_list_ir_checks 操作。"""
        target["has_scope_function"] = bool(scope_ir)
        target["has_external_dict_list_make_declaration"] = (
            'declare i8* @"dep__make_dict_list"' in ir
        )
        target["has_external_destructor_declaration"] = (
            'declare void @"dep__Box____del__"' in ir
        )
        target["has_external_global_declaration"] = (
            '@"dep__released" = external global i64' in ir
        )
        target["does_not_define_external_dict_list_make"] = (
            'define i8* @"dep__make_dict_list"' not in ir
        )
        target["does_not_define_external_destructor"] = (
            'define void @"dep__Box____del__"' not in ir
        )
        target["scope_frees_outer_dict"] = 'call void @"cy_dict_free"' in scope_ir
        target["module_ir_calls_external_destructor"] = (
            'call void @"dep__Box____del__"' in ir
        )
        target["module_ir_frees_inner_list"] = 'call void @"cy_list_free"' in ir

    state.fill_dict_list_ir_checks = fill_dict_list_ir_checks

    def fill_dict_list_parameter_ir_checks(
        ir: str, consume_ir: str, main_ir: str, target: dict[str, bool]
    ) -> None:
        """提供工具层的 fill_dict_list_parameter_ir_checks 操作。"""
        target["has_consume_function"] = bool(consume_ir)
        target["has_external_dict_list_make_declaration"] = (
            'declare i8* @"dep__make_dict_list"' in ir
        )
        target["has_external_destructor_declaration"] = (
            'declare void @"dep__Box____del__"' in ir
        )
        target["has_external_global_declaration"] = (
            '@"dep__released" = external global i64' in ir
        )
        target["does_not_define_external_dict_list_make"] = (
            'define i8* @"dep__make_dict_list"' not in ir
        )
        target["does_not_define_external_destructor"] = (
            'define void @"dep__Box____del__"' not in ir
        )
        target["consume_frees_outer_dict"] = 'call void @"cy_dict_free"' in consume_ir
        target["module_ir_calls_external_destructor"] = (
            'call void @"dep__Box____del__"' in ir
        )
        target["module_ir_frees_inner_list"] = 'call void @"cy_list_free"' in ir
        target["caller_has_no_call_exception_cleanup"] = (
            "call_exception_cleanup" not in main_ir
        )

    state.fill_dict_list_parameter_ir_checks = fill_dict_list_parameter_ir_checks

    def fill_list_tuple_parameter_ir_checks(
        ir: str, consume_ir: str, main_ir: str, target: dict[str, bool]
    ) -> None:
        """提供工具层的 fill_list_tuple_parameter_ir_checks 操作。"""
        target["has_consume_function"] = bool(consume_ir)
        target["has_external_list_tuple_make_declaration"] = (
            'declare i8* @"dep__make_list_tuple"' in ir
        )
        target["has_external_destructor_declaration"] = (
            'declare void @"dep__Box____del__"' in ir
        )
        target["has_external_global_declaration"] = (
            '@"dep__released" = external global i64' in ir
        )
        target["does_not_define_external_list_tuple_make"] = (
            'define i8* @"dep__make_list_tuple"' not in ir
        )
        target["does_not_define_external_destructor"] = (
            'define void @"dep__Box____del__"' not in ir
        )
        target["consume_uses_tuple_dtor"] = "__cy_tuple_dtor_" in consume_ir
        target["consume_frees_outer_list"] = 'call void @"cy_list_free"' in consume_ir
        target["module_ir_calls_external_destructor"] = (
            'call void @"dep__Box____del__"' in ir
        )
        target["caller_has_no_call_exception_cleanup"] = (
            "call_exception_cleanup" not in main_ir
        )

    state.fill_list_tuple_parameter_ir_checks = fill_list_tuple_parameter_ir_checks

    def fill_list_tuple_ir_checks(
        ir: str, scope_ir: str, target: dict[str, bool]
    ) -> None:
        """提供工具层的 fill_list_tuple_ir_checks 操作。"""
        target["has_scope_function"] = bool(scope_ir)
        target["has_external_list_tuple_make_declaration"] = (
            'declare i8* @"dep__make_list_tuple"' in ir
        )
        target["has_external_destructor_declaration"] = (
            'declare void @"dep__Box____del__"' in ir
        )
        target["has_external_global_declaration"] = (
            '@"dep__released" = external global i64' in ir
        )
        target["does_not_define_external_list_tuple_make"] = (
            'define i8* @"dep__make_list_tuple"' not in ir
        )
        target["does_not_define_external_destructor"] = (
            'define void @"dep__Box____del__"' not in ir
        )
        target["scope_uses_tuple_dtor"] = "__cy_tuple_dtor_" in scope_ir
        target["scope_frees_outer_list"] = 'call void @"cy_list_free"' in scope_ir
        target["module_ir_calls_external_destructor"] = (
            'call void @"dep__Box____del__"' in ir
        )

    state.fill_list_tuple_ir_checks = fill_list_tuple_ir_checks

    def fill_dict_variant_list_ir_checks(
        ir: str, scope_ir: str, target: dict[str, bool]
    ) -> None:
        """提供工具层的 fill_dict_variant_list_ir_checks 操作。"""
        target["has_scope_function"] = bool(scope_ir)
        target["has_external_dict_variant_list_make_declaration"] = (
            'declare i8* @"dep__make_dict_variant_list"' in ir
        )
        target["has_external_destructor_declaration"] = (
            'declare void @"dep__Box____del__"' in ir
        )
        target["has_external_global_declaration"] = (
            '@"dep__released" = external global i64' in ir
        )
        target["does_not_define_external_dict_variant_list_make"] = (
            'define i8* @"dep__make_dict_variant_list"' not in ir
        )
        target["does_not_define_external_destructor"] = (
            'define void @"dep__Box____del__"' not in ir
        )
        target["scope_frees_outer_dict"] = 'call void @"cy_dict_free"' in scope_ir
        target["module_ir_calls_external_destructor"] = (
            'call void @"dep__Box____del__"' in ir
        )
        target["module_ir_frees_inner_list"] = 'call void @"cy_list_free"' in ir

    state.fill_dict_variant_list_ir_checks = fill_dict_variant_list_ir_checks

    def fill_dict_variant_list_parameter_ir_checks(
        ir: str, consume_ir: str, main_ir: str, target: dict[str, bool]
    ) -> None:
        """提供工具层的 fill_dict_variant_list_parameter_ir_checks 操作。"""
        target["has_consume_function"] = bool(consume_ir)
        target["has_external_dict_variant_list_make_declaration"] = (
            'declare i8* @"dep__make_dict_variant_list"' in ir
        )
        target["has_external_destructor_declaration"] = (
            'declare void @"dep__Box____del__"' in ir
        )
        target["has_external_global_declaration"] = (
            '@"dep__released" = external global i64' in ir
        )
        target["does_not_define_external_dict_variant_list_make"] = (
            'define i8* @"dep__make_dict_variant_list"' not in ir
        )
        target["does_not_define_external_destructor"] = (
            'define void @"dep__Box____del__"' not in ir
        )
        target["consume_frees_outer_dict"] = 'call void @"cy_dict_free"' in consume_ir
        target["module_ir_calls_external_destructor"] = (
            'call void @"dep__Box____del__"' in ir
        )
        target["module_ir_frees_inner_list"] = 'call void @"cy_list_free"' in ir
        target["caller_has_no_call_exception_cleanup"] = (
            "call_exception_cleanup" not in main_ir
        )

    state.fill_dict_variant_list_parameter_ir_checks = (
        fill_dict_variant_list_parameter_ir_checks
    )

    def fill_tuple_set_ir_checks(
        ir: str, scope_ir: str, target: dict[str, bool]
    ) -> None:
        """提供工具层的 fill_tuple_set_ir_checks 操作。"""
        target["has_scope_function"] = bool(scope_ir)
        target["has_external_tuple_set_make_declaration"] = (
            'declare {i8*} @"dep__make_tuple_set"' in ir
        )
        target["has_external_destructor_declaration"] = (
            'declare void @"dep__Box____del__"' in ir
        )
        target["has_external_global_declaration"] = (
            '@"dep__released" = external global i64' in ir
        )
        target["does_not_define_external_tuple_set_make"] = (
            'define {i8*} @"dep__make_tuple_set"' not in ir
        )
        target["does_not_define_external_destructor"] = (
            'define void @"dep__Box____del__"' not in ir
        )
        target["scope_frees_inner_set"] = 'call void @"cy_set_free"' in scope_ir

    state.fill_tuple_set_ir_checks = fill_tuple_set_ir_checks

    def fill_tuple_set_parameter_ir_checks(
        ir: str, consume_ir: str, main_ir: str, target: dict[str, bool]
    ) -> None:
        """提供工具层的 fill_tuple_set_parameter_ir_checks 操作。"""
        target["has_consume_function"] = bool(consume_ir)
        target["has_external_tuple_set_make_declaration"] = (
            'declare {i8*} @"dep__make_tuple_set"' in ir
        )
        target["has_external_destructor_declaration"] = (
            'declare void @"dep__Box____del__"' in ir
        )
        target["has_external_global_declaration"] = (
            '@"dep__released" = external global i64' in ir
        )
        target["does_not_define_external_tuple_set_make"] = (
            'define {i8*} @"dep__make_tuple_set"' not in ir
        )
        target["does_not_define_external_destructor"] = (
            'define void @"dep__Box____del__"' not in ir
        )
        target["consume_frees_inner_set"] = 'call void @"cy_set_free"' in consume_ir
        target["caller_has_no_call_exception_cleanup"] = (
            "call_exception_cleanup" not in main_ir
        )

    state.fill_tuple_set_parameter_ir_checks = fill_tuple_set_parameter_ir_checks
