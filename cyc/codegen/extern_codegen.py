"""Runtime extern declarations with an explicit LLVM host boundary."""

from __future__ import annotations

from collections.abc import Sequence

from cyc.codegen.externs_host import ExternDeclCodegenHost
from cyc.eh_abi import (
    EH_BEGIN_CATCH_SYMBOL,
    EH_CAUGHT_EXCEPTION_MESSAGE_LEN_SYMBOL,
    EH_CAUGHT_EXCEPTION_MESSAGE_PTR_SYMBOL,
    EH_CAUGHT_EXCEPTION_PAYLOAD_SYMBOL,
    EH_CAUGHT_EXCEPTION_TYPE_ID_SYMBOL,
    EH_CLEANUP_STACK_DEACTIVATE_SYMBOL,
    EH_CLEANUP_STACK_DESTROY_SLOT_SYMBOL,
    EH_CLEANUP_STACK_DRAIN_AND_DESTROY_SYMBOL,
    EH_CLEANUP_STACK_DRAIN_SYMBOL,
    EH_CLEANUP_STACK_INIT_SYMBOL,
    EH_CLEANUP_STACK_MARK_SYMBOL,
    EH_CLEANUP_STACK_PUSH_SYMBOL,
    EH_END_CATCH_SYMBOL,
    EH_ENTER_ACTIVE_UNWIND_SYMBOL,
    EH_IS_ACTIVE_UNWIND_SYMBOL,
    EH_LEAVE_ACTIVE_UNWIND_SYMBOL,
    EH_RETHROW_SYMBOL,
    EH_TERMINATE_SYMBOL,
    EH_THROW_SYMBOL,
)
from cyc.grounding.grounded import is_supported_inline_primitive
from cyc.grounding.grounding_space import all_grounded_functions
from cyc.vref_abi import (
    TYPE_OBJECT_OWNED_RESULT_ALLOC_SYMBOL,
    TYPE_OBJECT_OWNED_RESULT_DESTROY_SYMBOL,
)

__all__: list[str] = [
    "declare_externs",
    "declare_runtime_function",
    "llvm_type_name",
]


def declare_runtime_function(
    host: ExternDeclCodegenHost,
    name: str,
    ret_type: object,
    arg_types: Sequence[object] = (),
) -> object:
    """Declare one runtime function through the shared IR provider."""

    return host._create_function(name, ret_type, arg_types)


def llvm_type_name(host: ExternDeclCodegenHost, name: str) -> object:
    """Map a grounded type name to the corresponding LLVM ABI type."""

    mapping = {
        "int8": host._int8,
        "uint8": host._int8,
        "int16": host._int16,
        "uint16": host._int16,
        "int32": host._int32,
        "uint32": host._int32,
        "int64": host._int64,
        "uint64": host._int64,
        "float32": host._float,
        "float64": host._double,
        "bool": host._int1,
        "str": host._str_type,
        "uref": host._ptr_to(host._int8),
        "None": host._void,
        "NoneType": host._void,
    }
    return mapping.get(name, host._int64)


def declare_externs(host: ExternDeclCodegenHost) -> None:
    """Declare all runtime symbols consumed by generated LLVM IR."""

    host._set_str_llvm_type(host._struct_type([host._ptr_to(host._int8), host._int64]))
    declared_symbols: set[str] = set()
    for grounded in all_grounded_functions():
        if is_supported_inline_primitive(grounded):
            continue
        symbol = grounded.c_symbol or grounded.name
        declared_symbols.add(symbol)
        _ = declare_runtime_function(
            host,
            symbol,
            llvm_type_name(host, grounded.return_type),
            [llvm_type_name(host, t) for t in grounded.params],
        )
    _declare_memory_externs(host)
    _declare_list_externs(host)
    _declare_dict_externs(host)
    _declare_set_externs(host)
    _declare_eh_externs(host)
    if "cy_panic_null_ref" not in declared_symbols:
        _ = declare_runtime_function(host, "cy_panic_null_ref", host._void)


def _declare_memory_externs(host: ExternDeclCodegenHost) -> None:
    i8_ptr = host._ptr_to(host._int8)
    _ = declare_runtime_function(host, "malloc", host._ptr_to(host._int64), [host._int64])
    _ = declare_runtime_function(host, "realloc", i8_ptr, [i8_ptr, host._int64])
    _ = declare_runtime_function(host, "cy_alloc", i8_ptr, [host._int64, host._int64])
    _ = declare_runtime_function(host, "cy_dealloc", host._void, [i8_ptr])
    _ = declare_runtime_function(
        host,
        TYPE_OBJECT_OWNED_RESULT_ALLOC_SYMBOL,
        i8_ptr,
        [
            host._ptr_to(host._type_object_owned_result_type),
            host._ptr_to(host._type_object_result_layout_descriptor_type),
        ],
    )
    _ = declare_runtime_function(
        host,
        TYPE_OBJECT_OWNED_RESULT_DESTROY_SYMBOL,
        host._void,
        [host._ptr_to(host._type_object_owned_result_type)],
    )


def _declare_list_externs(host: ExternDeclCodegenHost) -> None:
    i8_ptr = host._ptr_to(host._int8)
    _ = declare_runtime_function(host, "cy_list_create", i8_ptr, [host._int64])
    _ = declare_runtime_function(host, "cy_list_free", host._void, [i8_ptr])
    _ = declare_runtime_function(host, "cy_list_append", host._void, [i8_ptr, i8_ptr])
    _ = declare_runtime_function(host, "cy_list_get_ref", i8_ptr, [i8_ptr, host._int64])
    _ = declare_runtime_function(host, "cy_list_len", host._int64, [i8_ptr])
    _ = declare_runtime_function(
        host,
        "cy_list_slice",
        i8_ptr,
        [i8_ptr, host._int64, host._int64, host._int64, host._int64, host._int64],
    )
    _ = declare_runtime_function(
        host,
        "cy_list_set_slice",
        host._void,
        [
            i8_ptr,
            host._int64,
            host._int64,
            host._int64,
            host._int64,
            host._int64,
            i8_ptr,
        ],
    )
    _ = declare_runtime_function(
        host,
        "cy_list_elem_is_initialized",
        host._int64,
        [i8_ptr, host._int64],
    )
    _ = declare_runtime_function(
        host,
        "cy_list_elem_set_initialized",
        host._void,
        [i8_ptr, host._int64, host._int64],
    )
    _ = declare_runtime_function(
        host,
        "cy_list_elem_begin_destroy",
        host._int64,
        [i8_ptr, host._int64],
    )


def _declare_dict_externs(host: ExternDeclCodegenHost) -> None:
    i8_ptr = host._ptr_to(host._int8)
    hash_fn = host._fn_ptr_type(host._int64, [i8_ptr])
    eq_fn = host._fn_ptr_type(host._int64, [i8_ptr, i8_ptr])
    dtor_fn = host._fn_ptr_type(host._void, [i8_ptr])
    _ = declare_runtime_function(
        host,
        "cy_dict_create",
        i8_ptr,
        [host._int64, host._int64, host._int64, hash_fn, eq_fn, dtor_fn],
    )
    _ = declare_runtime_function(host, "cy_dict_free", host._void, [i8_ptr])
    _ = declare_runtime_function(
        host,
        "cy_dict_create_ex",
        i8_ptr,
        [host._int64, host._int64, host._int64, hash_fn, eq_fn, dtor_fn, dtor_fn],
    )
    _ = declare_runtime_function(
        host, "cy_dict_free_ex", host._void, [i8_ptr, host._int64]
    )
    _ = declare_runtime_function(host, "cy_dict_set", host._void, [i8_ptr, i8_ptr, i8_ptr])
    _ = declare_runtime_function(host, "cy_dict_get_ref", i8_ptr, [i8_ptr, i8_ptr])
    _ = declare_runtime_function(host, "cy_dict_key_ref", i8_ptr, [i8_ptr, host._int64])
    _ = declare_runtime_function(host, "cy_dict_value_ref", i8_ptr, [i8_ptr, host._int64])
    _ = declare_runtime_function(host, "cy_dict_contains", host._int64, [i8_ptr, i8_ptr])
    _ = declare_runtime_function(host, "cy_dict_remove", host._int64, [i8_ptr, i8_ptr])
    _ = declare_runtime_function(host, "cy_dict_len", host._int64, [i8_ptr])


def _declare_set_externs(host: ExternDeclCodegenHost) -> None:
    i8_ptr = host._ptr_to(host._int8)
    hash_fn = host._fn_ptr_type(host._int64, [i8_ptr])
    eq_fn = host._fn_ptr_type(host._int64, [i8_ptr, i8_ptr])
    dtor_fn = host._fn_ptr_type(host._void, [i8_ptr])
    _ = declare_runtime_function(
        host,
        "cy_set_create",
        i8_ptr,
        [host._int64, host._int64, hash_fn, eq_fn, dtor_fn],
    )
    _ = declare_runtime_function(host, "cy_set_free", host._void, [i8_ptr])
    _ = declare_runtime_function(
        host,
        "cy_set_create_ex",
        i8_ptr,
        [host._int64, host._int64, hash_fn, eq_fn, dtor_fn, dtor_fn],
    )
    _ = declare_runtime_function(
        host, "cy_set_free_ex", host._void, [i8_ptr, host._int64]
    )
    _ = declare_runtime_function(host, "cy_set_add", host._void, [i8_ptr, i8_ptr])
    _ = declare_runtime_function(host, "cy_set_elem_ref", i8_ptr, [i8_ptr, host._int64])
    _ = declare_runtime_function(host, "cy_set_contains", host._int64, [i8_ptr, i8_ptr])
    _ = declare_runtime_function(host, "cy_set_remove", host._int64, [i8_ptr, i8_ptr])
    _ = declare_runtime_function(host, "cy_set_len", host._int64, [i8_ptr])


def _declare_eh_externs(host: ExternDeclCodegenHost) -> None:
    i8_ptr = host._ptr_to(host._int8)
    _ = declare_runtime_function(host, EH_THROW_SYMBOL, host._void, [i8_ptr])
    _ = declare_runtime_function(host, EH_RETHROW_SYMBOL, host._void, [i8_ptr])
    _ = declare_runtime_function(host, EH_BEGIN_CATCH_SYMBOL, i8_ptr, [i8_ptr])
    _ = declare_runtime_function(host, EH_END_CATCH_SYMBOL, host._void)
    _ = declare_runtime_function(host, EH_TERMINATE_SYMBOL, host._void, [i8_ptr])
    _ = declare_runtime_function(host, EH_ENTER_ACTIVE_UNWIND_SYMBOL, host._int64)
    _ = declare_runtime_function(
        host, EH_LEAVE_ACTIVE_UNWIND_SYMBOL, host._void, [host._int64]
    )
    _ = declare_runtime_function(host, EH_IS_ACTIVE_UNWIND_SYMBOL, host._int64)
    i64_ptr = host._ptr_to(host._int64)
    dtor_ptr = host._fn_ptr_type(host._void, [i8_ptr])
    _ = declare_runtime_function(
        host, EH_CLEANUP_STACK_INIT_SYMBOL, host._void, [i8_ptr]
    )
    _ = declare_runtime_function(
        host, EH_CLEANUP_STACK_MARK_SYMBOL, host._int64, [i8_ptr]
    )
    _ = declare_runtime_function(
        host,
        EH_CLEANUP_STACK_PUSH_SYMBOL,
        host._int64,
        [i8_ptr, i8_ptr, dtor_ptr, dtor_ptr, host._int64],
    )
    _ = declare_runtime_function(
        host,
        EH_CLEANUP_STACK_DEACTIVATE_SYMBOL,
        host._void,
        [i8_ptr, host._int64],
    )
    _ = declare_runtime_function(
        host,
        EH_CLEANUP_STACK_DESTROY_SLOT_SYMBOL,
        host._void,
        [i8_ptr, i64_ptr, host._int64],
    )
    _ = declare_runtime_function(
        host,
        EH_CLEANUP_STACK_DRAIN_SYMBOL,
        host._void,
        [i8_ptr, host._int64, host._int64],
    )
    _ = declare_runtime_function(
        host,
        EH_CLEANUP_STACK_DRAIN_AND_DESTROY_SYMBOL,
        host._void,
        [i8_ptr, host._int64],
    )
    _ = declare_runtime_function(host, EH_CAUGHT_EXCEPTION_TYPE_ID_SYMBOL, host._int64, [i8_ptr])
    _ = declare_runtime_function(host, EH_CAUGHT_EXCEPTION_MESSAGE_PTR_SYMBOL, i8_ptr, [i8_ptr])
    _ = declare_runtime_function(
        host, EH_CAUGHT_EXCEPTION_MESSAGE_LEN_SYMBOL, host._int64, [i8_ptr]
    )
    _ = declare_runtime_function(host, EH_CAUGHT_EXCEPTION_PAYLOAD_SYMBOL, i8_ptr, [i8_ptr])
