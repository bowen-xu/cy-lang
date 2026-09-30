"""编译器 gate 的一个阶段实现。"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from tools.compiler_gate_probe_contract import COMPILER_GATE_ROOT

__all__: list[str] = []


class _CallableStoragePrepareState(Protocol):
    """声明 callable-storage prepare 阶段消费和发布的 state 能力。"""

    method_source: Callable[[str, str], str]
    codegen_calls_source: str
    codegen_container_cleanup_source: str
    codegen_types_source: str
    codegen_memory_source: str
    mir_functions_source: str
    mir_call_builtins_source: str
    mir_exceptions_source: str
    mir_constructors_source: str
    mir_call_attr_source: str
    mir_expressions_source: str
    expression_calls_source: str
    callable_cleanup_helpers_require_explicit_clean: bool
    container_dtor_source: str
    tuple_owned_dtor_source: str
    cleanup_wrapper_key_prefers_recursive_abi: bool
    closure_lifecycle_suffix_source: str
    closure_copy_source: str
    closure_release_source: str
    closure_lifecycle_helper_key_uses_capture_layout: bool
    callable_clean_thunk_source: str
    callable_clean_thunk_key_uses_capture_layout: bool
    llvm_tuple_type_source: str
    tuple_child_storage_abi_precedes_legacy_fallback: bool
    llvm_legacy_signature_source: str
    legacy_signature_handles_variant_family_explicitly: bool
    legacy_signature_variant_precedes_generic_type_fallback: bool
    runtime_callable_scanner_resolved_param_type_fallback: bool
    vref_callable_param_metadata_source: str
    vref_callable_param_metadata_resolved_type_fallback: bool
    vref_dispatch_param_retain_consumes_clean_callable_storage_abi: bool
    for_stmt_support_source: str
    stmt_base_support_source: str
    for_body_context_index: int
    for_target_update_index: int
    for_expr_check_index: int
    runtime_callable_source: str
    update_clean_context_source: str
    emit_store_source: str
    callable_iterator_construction_source: str
    clean_array_value_source: str
    callable_storage_match_source: str
    array_iter_lowering_source: str
    array_iter_source_metadata_source: str
    ref_array_iterator_source_source: str
    try_support_source: str
    catch_body_support_source: str
    finally_body_support_source: str
    nested_return_control_flow_source: str
    stmt_call_unwind_names_source: str
    call_unwind_names_source: str
    clean_callable_call_unwind_names_source: str
    array_callable_loop_context_preserves_clean_abi: bool
    call_param_type_helper_resolved_type_fallback: bool
    call_site_expected_type_resolved_type_fallback: bool


def run(state: _CallableStoragePrepareState) -> object:
    """执行当前 gate 阶段。

    Args:
        state: gate 阶段共享状态。

    Returns:
        更新后的 gate 状态。"""
    state.callable_cleanup_helpers_require_explicit_clean = (
        "clean: bool = False"
        not in state.method_source(
            state.codegen_calls_source, "_emit_callable_copy_value"
        )
        and "clean: bool = False"
        not in state.method_source(
            state.codegen_calls_source, "_emit_callable_free_value"
        )
        and (
            "clean: bool = False"
            not in state.method_source(
                state.codegen_container_cleanup_source, "_callable_dtor_for_type"
            )
        )
        and (
            "clean: bool"
            in state.method_source(
                state.codegen_calls_source, "_emit_callable_copy_value"
            )
        )
        and (
            "clean: bool"
            in state.method_source(
                state.codegen_calls_source, "_emit_callable_free_value"
            )
        )
        and (
            'reject_legacy_callable_value_generation("callable copy helper")'
            in state.method_source(
                state.codegen_calls_source, "_emit_callable_copy_value"
            )
        )
        and (
            'reject_legacy_callable_value_generation("callable free helper")'
            in state.method_source(
                state.codegen_calls_source, "_emit_callable_free_value"
            )
        )
        and (
            "_llvm_clean_callable_type(callable_type)"
            in state.method_source(
                state.codegen_calls_source, "_emit_callable_copy_value"
            )
        )
        and (
            "_llvm_clean_callable_type(callable_type)"
            in state.method_source(
                state.codegen_calls_source, "_emit_callable_free_value"
            )
        )
        and (
            "_llvm_callable_type_for_abi(callable_type, clean=clean)"
            not in state.method_source(
                state.codegen_calls_source, "_emit_callable_copy_value"
            )
        )
        and (
            "_llvm_callable_type_for_abi(callable_type, clean=clean)"
            not in state.method_source(
                state.codegen_calls_source, "_emit_callable_free_value"
            )
        )
        and (
            "clean: bool"
            in state.method_source(
                state.codegen_container_cleanup_source, "_callable_dtor_for_type"
            )
        )
        and (
            'reject_legacy_callable_value_generation("callable destructor wrapper")'
            in state.method_source(
                state.codegen_container_cleanup_source, "_callable_dtor_for_type"
            )
        )
        and (
            "__cy_callable_clean_dtor_"
            in state.method_source(
                state.codegen_container_cleanup_source, "_callable_dtor_for_type"
            )
        )
        and (
            "_llvm_clean_callable_type(hir_type)"
            in state.method_source(
                state.codegen_container_cleanup_source, "_callable_dtor_for_type"
            )
        )
        and (
            "_llvm_callable_type_for_abi(hir_type, clean=clean)"
            not in state.method_source(
                state.codegen_container_cleanup_source, "_callable_dtor_for_type"
            )
        )
    )
    # Container key construction lives in the extracted module-level emitter.
    # Keep this source probe aligned with the real owner instead of the thin mixin.
    state.container_dtor_source = state.codegen_container_cleanup_source
    state.tuple_owned_dtor_source = state.method_source(
        state.codegen_container_cleanup_source, "_tuple_owned_dtor_for_type"
    )
    recursive_container_abi_key = (
        "if callable_storage_abi is not None:\n"
        + "        abi_parts: list[str] = [callable_storage_abi.describe()]"
    )
    recursive_tuple_abi_key = (
        "if callable_storage_abi is not None:\n"
        + "            abi_parts = [callable_storage_abi.describe()]"
    )
    state.cleanup_wrapper_key_prefers_recursive_abi = (
        recursive_container_abi_key in state.container_dtor_source
        and recursive_tuple_abi_key in state.tuple_owned_dtor_source
        and (
            state.container_dtor_source.find(recursive_container_abi_key)
            < state.container_dtor_source.find("else:\n        abi_parts = []")
        )
        and (
            state.tuple_owned_dtor_source.find(recursive_tuple_abi_key)
            < state.tuple_owned_dtor_source.find(
                'else:\n            abi_parts = [abi or "legacy"'
            )
        )
    )
    state.closure_lifecycle_suffix_source = state.method_source(
        state.codegen_calls_source, "_closure_capture_lifecycle_suffix"
    )
    state.closure_copy_source = state.method_source(
        state.codegen_calls_source, "_closure_capture_copy_fn"
    )
    state.closure_release_source = state.method_source(
        state.codegen_calls_source, "_closure_capture_release_fn"
    )
    state.closure_lifecycle_helper_key_uses_capture_layout = (
        "def _closure_capture_lifecycle_suffix(" in state.codegen_calls_source
        and "abi.describe() if abi is not None else None"
        in state.closure_lifecycle_suffix_source
        and (
            "storage_abi_type_key(" in state.closure_lifecycle_suffix_source
            and "resolved_capture_type(captured)"
            in state.closure_lifecycle_suffix_source
        )
        and (
            "self._closure_capture_lifecycle_suffix(" in state.closure_copy_source
            and "metadata," in state.closure_copy_source
        )
        and (
            "self._closure_capture_lifecycle_suffix(" in state.closure_release_source
            and "metadata," in state.closure_release_source
        )
        and (
            'fn_name = f"__cy_closure_copy_{hir_func.name}"'
            not in state.closure_copy_source
        )
        and (
            'fn_name = f"__cy_closure_release_{hir_func.name}"'
            not in state.closure_release_source
        )
    )
    state.callable_clean_thunk_source = state.method_source(
        state.codegen_calls_source, "_callable_clean_thunk_for_target"
    )
    state.callable_clean_thunk_key_uses_capture_layout = (
        "capture_types = self._closure_capture_types(hir_func, metadata)"
        in state.callable_clean_thunk_source
        and "type_key = abi_identity_hash(storage_abi_type_key(func_type).stable_text())"
        in state.callable_clean_thunk_source
        and (
            "self._closure_capture_lifecycle_suffix(hir_func, capture_types, metadata)"
            in state.callable_clean_thunk_source
        )
        and (
            'f"__cy_callable_clean_thunk_{fn_name}_{type_key:016x}{capture_suffix}"'
            in state.callable_clean_thunk_source
        )
        and (
            state.callable_clean_thunk_source.find(
                "capture_types = self._closure_capture_types(hir_func, metadata)"
            )
            < state.callable_clean_thunk_source.find(
                "existing = self._func_cache.get(thunk_name)"
            )
        )
        and (
            'thunk_name = f"__cy_callable_clean_thunk_{fn_name}_{type_key:x}"'
            not in state.callable_clean_thunk_source
        )
    )
    state.llvm_tuple_type_source = state.method_source(
        state.codegen_types_source, "_llvm_tuple_type_for_abi"
    )
    state.tuple_child_storage_abi_precedes_legacy_fallback = (
        "elif element_storage_abi is not None:" in state.llvm_tuple_type_source
        and "self._llvm_type_for_callable_storage_abi(" in state.llvm_tuple_type_source
        and state.llvm_tuple_type_source.find("elif element_storage_abi is not None:")
        >= 0
        and (
            state.llvm_tuple_type_source.find(
                "element_types.append(self._llvm_legacy_signature_type(element_type))"
            )
            >= 0
        )
        and (
            state.llvm_tuple_type_source.find("elif element_storage_abi is not None:")
            < state.llvm_tuple_type_source.find(
                "element_types.append(self._llvm_legacy_signature_type(element_type))"
            )
        )
    )
    state.llvm_legacy_signature_source = state.method_source(
        state.codegen_types_source, "_llvm_legacy_signature_type"
    )
    state.legacy_signature_handles_variant_family_explicitly = (
        bool(
            state.method_source(
                state.codegen_types_source,
                "_llvm_legacy_variant_type",
            )
        )
        and "if is_variant_family_type(hir_type):" in state.llvm_legacy_signature_source
        and "return self._llvm_legacy_variant_type(hir_type)"
        in state.llvm_legacy_signature_source
    )
    state.legacy_signature_variant_precedes_generic_type_fallback = (
        state.legacy_signature_handles_variant_family_explicitly
        and state.llvm_legacy_signature_source.find(
            "if is_variant_family_type(hir_type):"
        )
        >= 0
        and (
            state.llvm_legacy_signature_source.find("return self._llvm_type(hir_type)")
            >= 0
        )
        and (
            state.llvm_legacy_signature_source.find(
                "if is_variant_family_type(hir_type):"
            )
            < state.llvm_legacy_signature_source.find(
                "return self._llvm_type(hir_type)"
            )
        )
    )
    state.runtime_callable_scanner_resolved_param_type_fallback = all(
        "params[param_index].type_annotation"
        in state.method_source(state.mir_functions_source, method_name)
        and "params[param_index]).resolved_type"
        in state.method_source(state.mir_functions_source, method_name)
        for method_name in (
            "_collect_legacy_callable_storage_target_names_from_call_target",
            "_collect_legacy_callable_storage_target_names_from_vref_call",
            "_collect_legacy_callable_storage_target_names_from_new",
        )
    )
    state.vref_callable_param_metadata_source = state.method_source(
        state.mir_functions_source, "_update_vref_callable_param_abi_metadata"
    )
    state.vref_callable_param_metadata_resolved_type_fallback = (
        "param.type_annotation or (param).resolved_type"
        in state.vref_callable_param_metadata_source
        and "actual.params[index].type_annotation"
        in state.vref_callable_param_metadata_source
        and "interface_method.params[index].type_annotation"
        in state.vref_callable_param_metadata_source
    )
    state.vref_dispatch_param_retain_consumes_clean_callable_storage_abi = (
        "clean_callable_storage_abi_for_type(param_type)"
        in state.method_source(
            (COMPILER_GATE_ROOT / "cyc/codegen/vref.py").read_text(encoding="utf-8"),
            "_emit_vref_dynamic_call",
        )
        and "callable_storage_abi=callable_storage_abi"
        in state.method_source(
            (COMPILER_GATE_ROOT / "cyc/codegen/vref.py").read_text(encoding="utf-8"),
            "_emit_vref_dynamic_call",
        )
        and (
            "clean_callable=clean_callable_param"
            in state.method_source(
                (COMPILER_GATE_ROOT / "cyc/codegen/vref.py").read_text(
                    encoding="utf-8"
                ),
                "_emit_vref_dynamic_call",
            )
        )
    )
    state.for_stmt_support_source = state.method_source(
        state.mir_functions_source, "_function_stmt_supports_zero_cost_fast_path"
    )
    state.stmt_base_support_source = state.method_source(
        state.mir_functions_source, "_function_stmt_base_supports_zero_cost_fast_path"
    )
    state.for_body_context_index = state.for_stmt_support_source.find(
        "body_context = self._copy_zero_cost_support_clean_context(clean_context)"
    )
    state.for_target_update_index = state.for_stmt_support_source.find(
        "self._update_zero_cost_support_context_from_for_targets(stmt, body_context)"
    )
    state.for_expr_check_index = state.for_stmt_support_source.find(
        "if not self._function_stmt_expressions_support_zero_cost_fast_path(stmt, "
        + "func, body_context):"
    )
    state.runtime_callable_source = state.method_source(
        state.mir_functions_source, "_expr_uses_runtime_callable_call"
    )
    state.update_clean_context_source = state.method_source(
        (COMPILER_GATE_ROOT / "cyc/mir/callable_tracking.py").read_text(
            encoding="utf-8"
        ),
        "_update_clean_callable_context_from_stmt",
    )
    state.emit_store_source = state.method_source(
        state.codegen_memory_source,
        "_retain_store_source",
    )
    state.callable_iterator_construction_source = state.method_source(
        state.mir_functions_source, "_expr_call_is_clean_callable_iterator_construction"
    )
    state.clean_array_value_source = state.method_source(
        state.mir_functions_source, "_expr_is_clean_callable_array_value"
    )
    state.callable_storage_match_source = state.method_source(
        state.mir_functions_source, "_call_returns_clean_callable_storage_matching"
    )
    state.array_iter_lowering_source = state.method_source(
        state.mir_call_builtins_source, "_lower_array_iter_call"
    )
    state.array_iter_source_metadata_source = state.method_source(
        state.mir_call_builtins_source,
        "_apply_array_iterator_source_callable_storage_abi",
    )
    state.ref_array_iterator_source_source = state.method_source(
        state.mir_call_builtins_source, "_is_ref_array_iterator_source_expr"
    )
    state.try_support_source = state.method_source(
        state.mir_exceptions_source, "_try_supports_zero_cost_fast_path"
    )
    state.catch_body_support_source = state.method_source(
        state.mir_exceptions_source, "_zero_cost_catch_body_supports_fast_path"
    )
    state.finally_body_support_source = state.method_source(
        state.mir_exceptions_source, "_finally_body_supports_zero_cost_cleanup"
    )
    state.nested_return_control_flow_source = state.method_source(
        state.mir_exceptions_source, "_nested_try_has_supported_return_control_flow"
    )
    state.stmt_call_unwind_names_source = state.method_source(
        state.mir_exceptions_source, "_stmt_call_unwind_exception_names"
    )
    state.call_unwind_names_source = state.method_source(
        state.mir_exceptions_source, "_call_unwind_exception_names_in_zero_cost_context"
    )
    state.clean_callable_call_unwind_names_source = state.method_source(
        state.mir_exceptions_source, "_clean_callable_call_unwind_exception_names"
    )
    state.array_callable_loop_context_preserves_clean_abi = (
        0
        <= state.for_body_context_index
        < state.for_target_update_index
        < state.for_expr_check_index
        and 'clean_callable_array_names=clean_context["callable_array"]'
        in state.stmt_base_support_source
        and (
            'clean_callable_array_iterator_names=clean_context["callable_array_iterator"]'
            in state.stmt_base_support_source
        )
        and (
            "clean_callable_array_names"
            in state.method_source(
                state.mir_functions_source, "_stmt_uses_dynamic_exception_abi_call"
            )
        )
        and (
            "clean_callable_array_iterator_names"
            in state.method_source(
                state.mir_functions_source, "_stmt_uses_dynamic_exception_abi_call"
            )
        )
        and (
            "self._expr_is_clean_callable_array_element(callee, clean_callable_array_names)"
            in state.runtime_callable_source
        )
        and (
            "clean_callable_array_names: set[str] | None = None"
            in state.update_clean_context_source
        )
        and (
            "clean_callable_array_iterator_names: set[str] | None = None"
            in state.update_clean_context_source
        )
        and (
            "clean_callable_array_names=clean_callable_array_names"
            in state.method_source(
                state.mir_functions_source, "_expr_uses_dynamic_exception_abi_call"
            )
        )
        and (
            "clean_callable_array_names: set[str] | None = None"
            in state.try_support_source
        )
        and (
            "clean_callable_array_iterator_names: set[str] | None = None"
            in state.try_support_source
        )
        and (
            'clean_callable_array_names = clean_context["clean_callable_array_names"]'
            in state.try_support_source
        )
        and ("clean_callable_array_names: set[str]" in state.catch_body_support_source)
        and (
            "self._clean_callable_targets_from_array_loop(nested, clean_callable_array_names)"
            in state.catch_body_support_source
        )
        and (
            "self._clean_callable_targets_from_array_iterator_loop("
            in state.catch_body_support_source
        )
        and (
            "clean_callable_array_names: set[str] | None = None"
            in state.finally_body_support_source
        )
        and (
            'clean_callable_array_names = clean_context["clean_callable_array_names"]'
            in state.finally_body_support_source
        )
        and (
            "self._clean_callable_targets_from_array_loop(nested, clean_callable_array_names)"
            in state.finally_body_support_source
        )
        and (
            "self._clean_callable_targets_from_array_iterator_loop("
            in state.finally_body_support_source
        )
        and (
            "clean_callable_array_names=clean_callable_array_names"
            in state.finally_body_support_source
        )
        and (
            'clean_callable_array_names=clean_context["clean_callable_array_names"]'
            in state.nested_return_control_flow_source
        )
        and (
            "clean_callable_array_iterator_names="
            + 'clean_context["clean_callable_array_iterator_names"]'
            in state.nested_return_control_flow_source
        )
        and (
            "clean_callable_array_names: set[str] | None = None"
            in state.stmt_call_unwind_names_source
        )
        and (
            "clean_callable_array_iterator_names: set[str] | None = None"
            in state.stmt_call_unwind_names_source
        )
        and (
            "clean_callable_array_names=clean_callable_array_names"
            in state.stmt_call_unwind_names_source
        )
        and (
            "clean_callable_array_iterator_names=clean_callable_array_iterator_names"
            in state.stmt_call_unwind_names_source
        )
        and (
            "clean_callable_array_names: set[str] | None = None"
            in state.call_unwind_names_source
        )
        and (
            "clean_callable_array_iterator_names: set[str] | None = None"
            in state.call_unwind_names_source
        )
        and (
            "clean_callable_array_names=clean_callable_array_names"
            in state.call_unwind_names_source
        )
        and (
            "clean_callable_array_iterator_names=clean_callable_array_iterator_names"
            in state.call_unwind_names_source
        )
        and (
            "clean_callable_array_names: set[str] | None = None"
            in state.clean_callable_call_unwind_names_source
        )
        and (
            "clean_callable_array_names=clean_callable_array_names"
            in state.clean_callable_call_unwind_names_source
        )
        and (
            "self._expr_is_clean_callable_array_value("
            in state.callable_iterator_construction_source
        )
        and (
            "self._expr_is_clean_callable_array_iterator_value("
            in state.callable_iterator_construction_source
        )
    )
    # 分片后同一 clean-context 数据流跨 callable_tracking、function lowering 与
    # exception lowering；按稳定 capability token 审计，避免依赖单个方法的排版。
    state.array_callable_loop_context_preserves_clean_abi = (
        all(
            token in state.mir_functions_source
            for token in (
                "clean_callable_array_names",
                "clean_callable_array_iterator_names",
                "_expr_is_clean_callable_array_element(",
                "_expr_is_clean_callable_array_value(",
                "_expr_is_clean_callable_array_iterator_value(",
            )
        )
        and all(
            token in state.update_clean_context_source
            for token in (
                "clean_callable_array_names",
                "clean_callable_array_iterator_names",
            )
        )
        and all(
            token in state.mir_exceptions_source
            for token in (
                "_clean_callable_targets_from_array_loop(",
                "_clean_callable_targets_from_array_iterator_loop(",
                "clean_callable_array_names=clean_callable_array_names",
                "clean_callable_array_iterator_names=clean_callable_array_iterator_names",
            )
        )
    )
    state.call_param_type_helper_resolved_type_fallback = (
        "param.type_annotation or param.resolved_type"
        in state.method_source(state.expression_calls_source, "_call_param_type_at")
    )
    state.call_site_expected_type_resolved_type_fallback = (
        "callee_params[index].type_annotation"
        in state.method_source(state.expression_calls_source, "_lower_call_expr")
        and "params[param_index].type_annotation"
        in state.method_source(
            state.mir_constructors_source, "_lower_constructor_arg_exprs"
        )
        and (
            "params[param_index].type_annotation"
            in state.method_source(
                state.mir_call_attr_source, "_lower_attr_call_args_with_callable_abi"
            )
        )
        and (
            "params[index].type_annotation"
            in state.method_source(
                state.mir_expressions_source, "_lower_operator_call_expr"
            )
        )
    )
