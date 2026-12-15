"""LLVM declarations for Cy runtime support symbols."""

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

__all__: list[str] = ["ExternDeclCodegenMixin"]


class ExternDeclCodegenMixin:
    """Declare C/runtime functions used by generated LLVM IR."""

    _str_llvm_type: object | None = None

    def _declare_runtime_function(
        self: ExternDeclCodegenHost,
        name: str,
        ret_type: object,
        arg_types: Sequence[object] = (),
    ) -> object:
        return self._create_function(name, ret_type, arg_types)

    def _llvm_type_name(self: ExternDeclCodegenHost, name: str) -> object:
        mapping = {
            "int8": self._int8,
            "uint8": self._int8,
            "int16": self._int16,
            "uint16": self._int16,
            "int32": self._int32,
            "uint32": self._int32,
            "int64": self._int64,
            "uint64": self._int64,
            "float32": self._float,
            "float64": self._double,
            "bool": self._int1,
            "str": self._str_type,
            "uref": self._ptr_to(self._int8),
            "None": self._void,
            "NoneType": self._void,
        }
        return mapping.get(name, self._int64)

    def _declare_externs(self: ExternDeclCodegenHost) -> None:
        str_type = self._struct_type(
            [self._ptr_to(self._int8), self._int64]
        )
        self._str_llvm_type = str_type
        declared_symbols: set[str] = set()
        for grounded in all_grounded_functions():
            if is_supported_inline_primitive(grounded):
                continue
            symbol = grounded.c_symbol or grounded.name
            declared_symbols.add(symbol)
            _ = self._declare_runtime_function(
                symbol,
                self._llvm_type_name(grounded.return_type),
                [self._llvm_type_name(t) for t in grounded.params],
            )
        self._declare_memory_externs()
        self._declare_list_externs()
        self._declare_dict_externs()
        self._declare_set_externs()
        self._declare_eh_externs()
        if "cy_panic_null_ref" not in declared_symbols:
            _ = self._declare_runtime_function("cy_panic_null_ref", self._void)

    def _declare_memory_externs(self: ExternDeclCodegenHost) -> None:
        i8_ptr = self._ptr_to(self._int8)
        _ = self._declare_runtime_function(
            "malloc", self._ptr_to(self._int64), [self._int64]
        )
        _ = self._declare_runtime_function("realloc", i8_ptr, [i8_ptr, self._int64])
        _ = self._declare_runtime_function("cy_alloc", i8_ptr, [self._int64, self._int64])
        _ = self._declare_runtime_function("cy_dealloc", self._void, [i8_ptr])
        _ = self._declare_runtime_function(
            TYPE_OBJECT_OWNED_RESULT_ALLOC_SYMBOL,
            i8_ptr,
            [
                self._ptr_to(self._type_object_owned_result_type),
                self._ptr_to(self._type_object_result_layout_descriptor_type),
            ],
        )
        _ = self._declare_runtime_function(
            TYPE_OBJECT_OWNED_RESULT_DESTROY_SYMBOL,
            self._void,
            [self._ptr_to(self._type_object_owned_result_type)],
        )

    def _declare_list_externs(self: ExternDeclCodegenHost) -> None:
        i8_ptr = self._ptr_to(self._int8)
        _ = self._declare_runtime_function("cy_list_create", i8_ptr, [self._int64])
        _ = self._declare_runtime_function("cy_list_free", self._void, [i8_ptr])
        _ = self._declare_runtime_function("cy_list_append", self._void, [i8_ptr, i8_ptr])
        _ = self._declare_runtime_function("cy_list_get_ref", i8_ptr, [i8_ptr, self._int64])
        _ = self._declare_runtime_function("cy_list_len", self._int64, [i8_ptr])
        _ = self._declare_runtime_function(
            "cy_list_slice",
            i8_ptr,
            [i8_ptr, self._int64, self._int64, self._int64, self._int64, self._int64],
        )
        _ = self._declare_runtime_function(
            "cy_list_set_slice",
            self._void,
            [
                i8_ptr,
                self._int64,
                self._int64,
                self._int64,
                self._int64,
                self._int64,
                i8_ptr,
            ],
        )
        _ = self._declare_runtime_function(
            "cy_list_elem_is_initialized",
            self._int64,
            [i8_ptr, self._int64],
        )
        _ = self._declare_runtime_function(
            "cy_list_elem_set_initialized",
            self._void,
            [i8_ptr, self._int64, self._int64],
        )
        _ = self._declare_runtime_function(
            "cy_list_elem_begin_destroy",
            self._int64,
            [i8_ptr, self._int64],
        )

    def _declare_dict_externs(self: ExternDeclCodegenHost) -> None:
        i8_ptr = self._ptr_to(self._int8)
        hash_fn = self._fn_ptr_type(self._int64, [i8_ptr])
        eq_fn = self._fn_ptr_type(self._int64, [i8_ptr, i8_ptr])
        dtor_fn = self._fn_ptr_type(self._void, [i8_ptr])
        _ = self._declare_runtime_function(
            "cy_dict_create",
            i8_ptr,
            [self._int64, self._int64, self._int64, hash_fn, eq_fn, dtor_fn],
        )
        _ = self._declare_runtime_function("cy_dict_free", self._void, [i8_ptr])
        _ = self._declare_runtime_function(
            "cy_dict_create_ex",
            i8_ptr,
            [self._int64, self._int64, self._int64, hash_fn, eq_fn, dtor_fn, dtor_fn],
        )
        _ = self._declare_runtime_function(
            "cy_dict_free_ex", self._void, [i8_ptr, self._int64]
        )
        _ = self._declare_runtime_function(
            "cy_dict_set", self._void, [i8_ptr, i8_ptr, i8_ptr]
        )
        _ = self._declare_runtime_function("cy_dict_get_ref", i8_ptr, [i8_ptr, i8_ptr])
        _ = self._declare_runtime_function("cy_dict_key_ref", i8_ptr, [i8_ptr, self._int64])
        _ = self._declare_runtime_function(
            "cy_dict_value_ref", i8_ptr, [i8_ptr, self._int64]
        )
        _ = self._declare_runtime_function(
            "cy_dict_contains", self._int64, [i8_ptr, i8_ptr]
        )
        _ = self._declare_runtime_function("cy_dict_remove", self._int64, [i8_ptr, i8_ptr])
        _ = self._declare_runtime_function("cy_dict_len", self._int64, [i8_ptr])

    def _declare_set_externs(self: ExternDeclCodegenHost) -> None:
        i8_ptr = self._ptr_to(self._int8)
        hash_fn = self._fn_ptr_type(self._int64, [i8_ptr])
        eq_fn = self._fn_ptr_type(self._int64, [i8_ptr, i8_ptr])
        dtor_fn = self._fn_ptr_type(self._void, [i8_ptr])
        _ = self._declare_runtime_function(
            "cy_set_create",
            i8_ptr,
            [self._int64, self._int64, hash_fn, eq_fn, dtor_fn],
        )
        _ = self._declare_runtime_function("cy_set_free", self._void, [i8_ptr])
        _ = self._declare_runtime_function(
            "cy_set_create_ex",
            i8_ptr,
            [self._int64, self._int64, hash_fn, eq_fn, dtor_fn, dtor_fn],
        )
        _ = self._declare_runtime_function(
            "cy_set_free_ex", self._void, [i8_ptr, self._int64]
        )
        _ = self._declare_runtime_function("cy_set_add", self._void, [i8_ptr, i8_ptr])
        _ = self._declare_runtime_function("cy_set_elem_ref", i8_ptr, [i8_ptr, self._int64])
        _ = self._declare_runtime_function("cy_set_contains", self._int64, [i8_ptr, i8_ptr])
        _ = self._declare_runtime_function("cy_set_remove", self._int64, [i8_ptr, i8_ptr])
        _ = self._declare_runtime_function("cy_set_len", self._int64, [i8_ptr])

    def _declare_eh_externs(self: ExternDeclCodegenHost) -> None:
        i8_ptr = self._ptr_to(self._int8)
        _ = self._declare_runtime_function(EH_THROW_SYMBOL, self._void, [i8_ptr])
        _ = self._declare_runtime_function(EH_RETHROW_SYMBOL, self._void, [i8_ptr])
        _ = self._declare_runtime_function(EH_BEGIN_CATCH_SYMBOL, i8_ptr, [i8_ptr])
        _ = self._declare_runtime_function(EH_END_CATCH_SYMBOL, self._void)
        _ = self._declare_runtime_function(EH_TERMINATE_SYMBOL, self._void, [i8_ptr])
        _ = self._declare_runtime_function(EH_ENTER_ACTIVE_UNWIND_SYMBOL, self._int64)
        _ = self._declare_runtime_function(
            EH_LEAVE_ACTIVE_UNWIND_SYMBOL, self._void, [self._int64]
        )
        _ = self._declare_runtime_function(EH_IS_ACTIVE_UNWIND_SYMBOL, self._int64)
        i64_ptr = self._ptr_to(self._int64)
        dtor_ptr = self._fn_ptr_type(self._void, [i8_ptr])
        _ = self._declare_runtime_function(
            EH_CLEANUP_STACK_INIT_SYMBOL, self._void, [i8_ptr]
        )
        _ = self._declare_runtime_function(
            EH_CLEANUP_STACK_MARK_SYMBOL, self._int64, [i8_ptr]
        )
        _ = self._declare_runtime_function(
            EH_CLEANUP_STACK_PUSH_SYMBOL,
            self._int64,
            [i8_ptr, i8_ptr, dtor_ptr, dtor_ptr, self._int64],
        )
        _ = self._declare_runtime_function(
            EH_CLEANUP_STACK_DEACTIVATE_SYMBOL,
            self._void,
            [i8_ptr, self._int64],
        )
        _ = self._declare_runtime_function(
            EH_CLEANUP_STACK_DESTROY_SLOT_SYMBOL,
            self._void,
            [i8_ptr, i64_ptr, self._int64],
        )
        _ = self._declare_runtime_function(
            EH_CLEANUP_STACK_DRAIN_SYMBOL,
            self._void,
            [i8_ptr, self._int64, self._int64],
        )
        _ = self._declare_runtime_function(
            EH_CLEANUP_STACK_DRAIN_AND_DESTROY_SYMBOL,
            self._void,
            [i8_ptr, self._int64],
        )
        _ = self._declare_runtime_function(
            EH_CAUGHT_EXCEPTION_TYPE_ID_SYMBOL, self._int64, [i8_ptr]
        )
        _ = self._declare_runtime_function(
            EH_CAUGHT_EXCEPTION_MESSAGE_PTR_SYMBOL, i8_ptr, [i8_ptr]
        )
        _ = self._declare_runtime_function(
            EH_CAUGHT_EXCEPTION_MESSAGE_LEN_SYMBOL, self._int64, [i8_ptr]
        )
        _ = self._declare_runtime_function(
            EH_CAUGHT_EXCEPTION_PAYLOAD_SYMBOL, i8_ptr, [i8_ptr]
        )
