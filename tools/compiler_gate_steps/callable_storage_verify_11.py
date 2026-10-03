"""编译器 gate 的一个阶段实现。"""

from __future__ import annotations

from typing import Protocol

__all__: list[str] = []


type _AbiDescription = str | None
type _AbiPair = tuple[str, _AbiDescription]
type _MemberAbiSet = tuple[_AbiDescription, ...] | None


class _CallableStorageVerifyState(Protocol):
    """声明 recursive callable-storage evidence 的消费边界。"""

    checks: dict[str, bool]
    container_retain_abis: list[_AbiPair]
    set_array_retain_abis: list[_AbiDescription]
    tuple_retain_variant_member_abis: list[_MemberAbiSet]
    tuple_retain_container_abis: list[_AbiPair]
    tuple_retain_array_abis: list[_AbiDescription]
    return_copy_boundary_ok: bool
    call_arg_variant_member_abis: list[_MemberAbiSet]
    call_arg_container_abis: list[_AbiPair]
    call_arg_array_abis: list[_AbiDescription]
    invoke_arg_variant_member_abis: list[_MemberAbiSet]
    invoke_arg_container_abis: list[_AbiPair]
    invoke_arg_array_abis: list[_AbiDescription]
    vref_call_arg_variant_member_abis: list[_MemberAbiSet]
    vref_call_arg_container_abis: list[_AbiPair]
    vref_call_arg_array_abis: list[_AbiDescription]
    vref_dynamic_return_variant_abis: list[_AbiDescription]
    vref_dynamic_return_bindings: list[tuple[_AbiDescription, str]]
    type_object_arg_variant_member_abis: list[_MemberAbiSet]
    type_object_arg_container_abis: list[_AbiPair]
    type_object_arg_array_abis: list[_AbiDescription]
    object_lifecycle_arg_variant_member_abis: list[_MemberAbiSet]
    object_lifecycle_arg_container_abis: list[_AbiPair]
    object_lifecycle_arg_array_abis: list[_AbiDescription]
    array_initializer_variant_member_abis: list[_MemberAbiSet]
    array_initializer_container_abis: list[_AbiPair]
    variant_new_member_variant_abis: list[_MemberAbiSet]
    variant_new_member_container_abis: list[_AbiPair]
    store_source_variant_member_abis: list[_MemberAbiSet]
    store_source_container_abis: list[_AbiPair]
    store_source_array_abis: list[_AbiDescription]
    store_target_fallback_tuple_abis: list[_AbiDescription]
    store_target_fallback_variant_member_abis: list[_MemberAbiSet]
    store_target_fallback_container_abis: list[_AbiPair]
    store_target_fallback_array_abis: list[_AbiDescription]
    container_cleanup_abis: list[_AbiPair]
    cleanup_wrapper_key_prefers_recursive_abi: bool
    runtime_lifecycle_layout_member_abis: list[tuple[_AbiDescription, _AbiDescription]]
    runtime_lifecycle_destroy_member_abis: list[tuple[_AbiDescription, _AbiDescription]]
    variant_runtime_lifecycle_wrapper_key_uses_member_abi: bool
    closure_lifecycle_helper_key_uses_capture_layout: bool
    callable_clean_thunk_key_uses_capture_layout: bool
    codegen_helper_symbols_use_stable_abi_hash: bool


def run(state: _CallableStorageVerifyState) -> object:
    """执行当前 gate 阶段。

    Args:
        state: gate 阶段共享状态。

    Returns:
        更新后的 gate 状态。"""
    state.checks.update(
        {
            "container_value_retain_consumes_child_recursive_abi": (
                "list",
                "tuple(tuple(callable(clean)))",
            )
            in state.container_retain_abis
            and ("dict", "tuple(tuple(callable(clean)))") in state.container_retain_abis
            and (
                ("set", "tuple(tuple(callable(clean)))") in state.container_retain_abis
            ),
            "set_array_value_retain_consumes_element_recursive_abi": "array(tuple(callable(clean)))"
            in state.set_array_retain_abis,
            "tuple_value_retain_consumes_child_recursive_abi": (
                "tuple(callable(clean))",
                "list(callable(clean))",
            )
            in state.tuple_retain_variant_member_abis
            and ("list", "tuple(tuple(callable(clean)))")
            in state.tuple_retain_container_abis
            and (
                ("dict", "tuple(tuple(callable(clean)))")
                in state.tuple_retain_container_abis
            )
            and (
                ("set", "tuple(tuple(callable(clean)))")
                in state.tuple_retain_container_abis
            )
            and ("array(tuple(callable(clean)))" in state.tuple_retain_array_abis),
            "return_copy_value_boundary_consumes_recursive_abi": state.return_copy_boundary_ok,
            "call_argument_value_boundary_consumes_recursive_abi": (
                "tuple(callable(clean))",
                "list(callable(clean))",
            )
            in state.call_arg_variant_member_abis
            and ("list", "tuple(tuple(callable(clean)))")
            in state.call_arg_container_abis
            and (
                ("dict", "tuple(tuple(callable(clean)))")
                in state.call_arg_container_abis
            )
            and (
                ("set", "tuple(tuple(callable(clean)))")
                in state.call_arg_container_abis
            )
            and ("array(tuple(callable(clean)))" in state.call_arg_array_abis),
            "invoke_argument_value_boundary_consumes_recursive_abi": (
                "tuple(callable(clean))",
                "list(callable(clean))",
            )
            in state.invoke_arg_variant_member_abis
            and ("list", "tuple(tuple(callable(clean)))")
            in state.invoke_arg_container_abis
            and (
                ("dict", "tuple(tuple(callable(clean)))")
                in state.invoke_arg_container_abis
            )
            and (
                ("set", "tuple(tuple(callable(clean)))")
                in state.invoke_arg_container_abis
            )
            and ("array(tuple(callable(clean)))" in state.invoke_arg_array_abis),
            "vref_dynamic_call_argument_consumes_recursive_abi": (
                "tuple(callable(clean))",
                "list(callable(clean))",
            )
            in state.vref_call_arg_variant_member_abis
            and ("list", "tuple(tuple(callable(clean)))")
            in state.vref_call_arg_container_abis
            and (
                ("dict", "tuple(tuple(callable(clean)))")
                in state.vref_call_arg_container_abis
            )
            and (
                ("set", "tuple(tuple(callable(clean)))")
                in state.vref_call_arg_container_abis
            )
            and ("array(tuple(callable(clean)))" in state.vref_call_arg_array_abis),
            "vref_dynamic_call_return_consumes_recursive_abi": (
                "variant(tuple(callable(clean)), list(callable(clean)))"
            )
            in state.vref_dynamic_return_variant_abis
            and any(
                (
                    storage_abi
                    == "variant(tuple(callable(clean)), list(callable(clean)))"
                    and "{i32, [2 x i8]}" not in value_type
                    for storage_abi, value_type in state.vref_dynamic_return_bindings
                )
            ),
            "type_object_dispatch_argument_consumes_recursive_abi": (
                "tuple(callable(clean))",
                "list(callable(clean))",
            )
            in state.type_object_arg_variant_member_abis
            and ("list", "tuple(tuple(callable(clean)))")
            in state.type_object_arg_container_abis
            and (
                ("dict", "tuple(tuple(callable(clean)))")
                in state.type_object_arg_container_abis
            )
            and (
                ("set", "tuple(tuple(callable(clean)))")
                in state.type_object_arg_container_abis
            )
            and ("array(tuple(callable(clean)))" in state.type_object_arg_array_abis),
            "object_lifecycle_constructor_argument_consumes_recursive_abi": (
                "tuple(callable(clean))",
                "list(callable(clean))",
            )
            in state.object_lifecycle_arg_variant_member_abis
            and ("list", "tuple(tuple(callable(clean)))")
            in state.object_lifecycle_arg_container_abis
            and (
                ("dict", "tuple(tuple(callable(clean)))")
                in state.object_lifecycle_arg_container_abis
            )
            and (
                ("set", "tuple(tuple(callable(clean)))")
                in state.object_lifecycle_arg_container_abis
            )
            and (
                "array(tuple(callable(clean)))" in state.object_lifecycle_arg_array_abis
            ),
            "array_initializer_value_boundary_consumes_recursive_abi": (
                "tuple(callable(clean))",
                "list(callable(clean))",
            )
            in state.array_initializer_variant_member_abis
            and ("list", "tuple(tuple(callable(clean)))")
            in state.array_initializer_container_abis
            and (
                ("dict", "tuple(tuple(callable(clean)))")
                in state.array_initializer_container_abis
            )
            and (
                ("set", "tuple(tuple(callable(clean)))")
                in state.array_initializer_container_abis
            ),
            "variant_new_member_value_boundary_consumes_recursive_abi": (
                "tuple(callable(clean))",
                "list(callable(clean))",
            )
            in state.variant_new_member_variant_abis
            and ("list", "tuple(tuple(callable(clean)))")
            in state.variant_new_member_container_abis
            and (
                ("dict", "tuple(tuple(callable(clean)))")
                in state.variant_new_member_container_abis
            )
            and (
                ("set", "tuple(tuple(callable(clean)))")
                in state.variant_new_member_container_abis
            ),
            "store_source_value_boundary_consumes_recursive_abi": (
                "tuple(callable(clean))",
                "list(callable(clean))",
            )
            in state.store_source_variant_member_abis
            and ("list", "tuple(tuple(callable(clean)))")
            in state.store_source_container_abis
            and (
                ("dict", "tuple(tuple(callable(clean)))")
                in state.store_source_container_abis
            )
            and (
                ("set", "tuple(tuple(callable(clean)))")
                in state.store_source_container_abis
            )
            and ("array(tuple(callable(clean)))" in state.store_source_array_abis),
            "store_target_value_boundary_consumes_recursive_abi": "tuple(callable(clean))"
            in state.store_target_fallback_tuple_abis
            and ("tuple(callable(clean))", "list(callable(clean))")
            in state.store_target_fallback_variant_member_abis
            and (
                ("list", "tuple(tuple(callable(clean)))")
                in state.store_target_fallback_container_abis
            )
            and (
                ("dict", "tuple(tuple(callable(clean)))")
                in state.store_target_fallback_container_abis
            )
            and (
                ("set", "tuple(tuple(callable(clean)))")
                in state.store_target_fallback_container_abis
            )
            and (
                "array(tuple(callable(clean)))"
                in state.store_target_fallback_array_abis
            ),
            "container_cleanup_wrapper_consumes_recursive_abi": (
                "list",
                "list(tuple(tuple(callable(clean))))",
            )
            in state.container_cleanup_abis
            and ("dict", "dict_value(tuple(tuple(callable(clean))))")
            in state.container_cleanup_abis
            and (
                ("set", "set(tuple(tuple(callable(clean))))")
                in state.container_cleanup_abis
            )
            and state.cleanup_wrapper_key_prefers_recursive_abi,
            "variant_runtime_lifecycle_wrappers_consume_member_recursive_abi": (
                "tuple(tuple(callable(clean)))",
                None,
            )
            in state.runtime_lifecycle_layout_member_abis
            and ("tuple(tuple(callable(clean)))", None)
            in state.runtime_lifecycle_destroy_member_abis
            and state.variant_runtime_lifecycle_wrapper_key_uses_member_abi,
            "closure_lifecycle_helpers_key_by_capture_layout": (
                state.closure_lifecycle_helper_key_uses_capture_layout
            ),
            "callable_clean_thunk_key_by_capture_layout": (
                state.callable_clean_thunk_key_uses_capture_layout
            ),
            "codegen_helper_symbols_use_stable_abi_hash": (
                state.codegen_helper_symbols_use_stable_abi_hash
            ),
        }
    )
