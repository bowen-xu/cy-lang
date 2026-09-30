"""callable storage ABI gate 的 union、cleanup 与生命周期探针。"""

from __future__ import annotations

from typing import Protocol, cast

from tools.compiler_gate_probe_contract import compiler_gate_probe_errors
from tools.compiler_gate_state import CompilerGateState

__all__: list[str] = []


class _DescribedValue(Protocol):
    """Gate probe value exposing the stable callable-ABI description API."""

    def describe(self) -> str:
        """Return the stable ABI description used by probe assertions."""

        ...


def _describe_storage_abi(value: object) -> str | None:
    """Describe an optional ABI value without widening the gate state contract."""

    if value is None:
        return None
    return cast(_DescribedValue, value).describe()


def run(state: CompilerGateState) -> object:
    """运行 union、cleanup 和异常 scanner 的组合探针。"""
    state.array_cleanup_wrapper_seen_offset = len(state.seen_array_cleanup_abis)
    if state.abis["list_tuple"] is not None:
        state.layout_codegen._cleanup_fn_for_type(
            state.list_tuple_type, callable_storage_abi=state.abis["list_tuple"]
        )
    if state.abis["dict_tuple"] is not None:
        state.layout_codegen._cleanup_fn_for_type(
            state.dict_tuple_type, callable_storage_abi=state.abis["dict_tuple"]
        )
    if state.abis["set_tuple"] is not None:
        state.layout_codegen._cleanup_fn_for_type(
            state.set_tuple_type, callable_storage_abi=state.abis["set_tuple"]
        )
    if state.abis["array_tuple"] is not None:
        state.layout_codegen._cleanup_fn_for_type(
            state.array_tuple_type, callable_storage_abi=state.abis["array_tuple"]
        )
    state.container_cleanup_abis = state.seen_container_cleanup_abis[
        state.container_cleanup_seen_offset :
    ]
    state.array_cleanup_wrapper_abis = state.seen_array_cleanup_abis[
        state.array_cleanup_wrapper_seen_offset :
    ]
    state.set_array_retain_seen_offset = len(state.seen_array_retain_abis)
    if state.abis["set_array"] is not None:
        if "cy_set_create" not in state.layout_codegen._llvm_module.globals:
            state.layout_codegen._declare_set_externs()
        state.fn = state.ll.create_function(
            state.layout_codegen._llvm_module,
            state.ll.create_function_type(state.layout_codegen._void, []),
            "callable_storage_abi_gate_set_array_retain",
        )
        state.block = state.fn.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(
            state.ll.create_ir_builder_at(state.block)
        )
        super(state.RecordingCodeGen, state.layout_codegen)._emit_set_copy_value(
            state.container_ptr,
            state.set_array_type,
            "set_array_copy",
            callable_storage_abi=state.abis["set_array"].children[0],
        )
        state.layout_codegen._builder.ret_void()
    state.set_array_retain_abis = state.seen_array_retain_abis[
        state.set_array_retain_seen_offset :
    ]
    state.runtime_lifecycle_layout_seen_offset = len(
        state.seen_layout_variant_member_abis
    )
    state.runtime_lifecycle_destroy_seen_offset = len(
        state.seen_variant_destroy_member_abis
    )
    if state.abis["lifecycle_variant"] is not None:
        state.layout_codegen._hash_lifecycle_callbacks_for_type(
            state.lifecycle_variant_type,
            callable_storage_abi=state.abis["lifecycle_variant"],
        )
    state.runtime_lifecycle_layout_member_abis = state.seen_layout_variant_member_abis[
        state.runtime_lifecycle_layout_seen_offset :
    ]
    state.runtime_lifecycle_destroy_member_abis = (
        state.seen_variant_destroy_member_abis[
            state.runtime_lifecycle_destroy_seen_offset :
        ]
    )
    state.thunk_member_selection_uses_hir_key = False
    state.thunk_codegen = state.LLVMCodeGen(
        "callable_storage_abi_gate_thunk_member_selection"
    )
    state.original_thunk_llvm_type = state.thunk_codegen._llvm_type

    def fail_thunk_llvm_type(hir_type: object) -> object:
        _ = hir_type
        raise AssertionError(
            "callable thunk variant member selection must not use LLVM layout"
        )

    state.fail_thunk_llvm_type = fail_thunk_llvm_type
    try:
        state.thunk_codegen.set_llvm_type_probe(state.fail_thunk_llvm_type)
        state.thunk_member_selection_uses_hir_key = (
            state.thunk_codegen._variant_return_member_index(
                state.variant_type, state.variant_type.members[0]
            )
            == 0
        )
    except AssertionError as exc:
        state.errors.append(str(exc))
    finally:
        state.thunk_codegen.set_llvm_type_probe(state.original_thunk_llvm_type)
    state.union_type = state.HirUnionType(members=list(state.variant_type.members))
    union_extract_abis: list[str | None] = []
    state.union_extract_abis = union_extract_abis

    class UnionExtractRecordingCodeGen(state.LLVMCodeGen):
        """记录 union extract 使用的递归 callable storage ABI。"""

        def _llvm_type_for_callable_storage_abi(
            self, hir_type: object, callable_storage_abi: object
        ) -> object:
            if repr(hir_type) == repr(state.variant_type.members[0]):
                union_extract_abis.append(
                    _describe_storage_abi(callable_storage_abi)
                )
            return super()._llvm_type_for_callable_storage_abi(
                hir_type, callable_storage_abi
            )

    state.UnionExtractRecordingCodeGen = UnionExtractRecordingCodeGen
    state.union_codegen = state.UnionExtractRecordingCodeGen(
        "callable_storage_abi_gate_union_extract"
    )
    state.union_abi = state.clean_callable_storage_abi_for_type(state.union_type)
    if state.union_abi is None:
        state.errors.append("union callable storage ABI was not inferred")
    else:
        state.fn = state.ll.create_function(
            state.union_codegen._llvm_module,
            state.ll.create_function_type(state.union_codegen._void, []),
            "probe",
        )
        state.block = state.fn.append_basic_block("entry")
        state.union_codegen.set_codegen_builder(
            state.ll.create_ir_builder_at(state.block)
        )
        state.union_value = state.ll.create_constant(
            state.union_codegen._llvm_variant_type(
                state.union_type, callable_storage_abi=state.union_abi
            ),
            None,
        )
        union_extract_abis.clear()
        state.union_codegen._extract_callable_union_arg(
            state.union_value, state.variant_type.members[0]
        )
        state.union_codegen._builder.ret_void()
    state.union_constructor_match_ok = False
    try:
        state.union_value_ref = state.HirNameRef(name="f")
        state.union_value_ref.resolved_type = state.callable_int
        state.union_tuple_value = state.HirTupleLiteral(
            elements=[state.union_value_ref]
        )
        state.union_tuple_value.resolved_type = state.union_type.members[0]
        state.union_constructor = state.HirVariantConsExpr(
            variant_type=state.union_type,
            value=state.union_tuple_value,
            selected_index=0,
        )
        state.union_constructor.resolved_type = state.union_type
        state.union_constructor_match_ok = (
            state.MirLowerer()._expr_matches_clean_callable_storage(
                state.union_constructor, state.union_type, state.union_abi, {"f"}
            )
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "union variant constructor recursive storage probe failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    state.union_runtime_callable_storage_ok = (
        state.union_abi is not None
        and state.UnionExtractRecordingCodeGen(
            "callable_storage_abi_gate_union_runtime_callable_storage"
        )._variant_contains_runtime_callable_storage(state.union_type)
    )
    state.exception_scanner_context_omissions = (
        state.exception_scanner_clean_context_omissions()
    )
    state.checks = {}
