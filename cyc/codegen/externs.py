"""LLVM declarations for Cy runtime support symbols."""

from __future__ import annotations

import llvmlite.ir as ll

from cyc.eh_abi import (
    EH_BEGIN_CATCH_SYMBOL,
    EH_CAUGHT_EXCEPTION_MESSAGE_LEN_SYMBOL,
    EH_CAUGHT_EXCEPTION_MESSAGE_PTR_SYMBOL,
    EH_CAUGHT_EXCEPTION_PAYLOAD_SYMBOL,
    EH_CAUGHT_EXCEPTION_TYPE_ID_SYMBOL,
    EH_END_CATCH_SYMBOL,
    EH_RETHROW_SYMBOL,
    EH_THROW_SYMBOL,
)
from cyc.grounding.grounding_space import all_grounded_functions
from cyc.codegen.inline_builtins import is_supported_inline_primitive
from cyc.vref_abi import (
    TYPE_OBJECT_OWNED_RESULT_ALLOC_SYMBOL,
    TYPE_OBJECT_OWNED_RESULT_DESTROY_SYMBOL,
)


class ExternDeclCodegenMixin:
    """Declare C/runtime functions used by generated LLVM IR."""

    def _llvm_type_name(self, name: str):
        mapping = {
            "int8": self._int8,
            "uint8": self._int8,
            "int16": ll.IntType(16),
            "uint16": ll.IntType(16),
            "int32": self._int32,
            "uint32": self._int32,
            "int64": self._int64,
            "uint64": self._int64,
            "float32": ll.FloatType(),
            "float64": self._double,
            "bool": self._int1,
            "str": self._str_type,
            "None": self._void,
            "NoneType": self._void,
        }
        return mapping.get(name, self._int64)

    def _declare_externs(self) -> None:
        self._str_llvm_type = ll.LiteralStructType([ll.PointerType(self._int8), self._int64])
        for grounded in all_grounded_functions():
            if is_supported_inline_primitive(grounded):
                self._define_inline_builtin(grounded)
                continue
            ll.Function(
                self._llvm_module,
                ll.FunctionType(
                    self._llvm_type_name(grounded.return_type),
                    [self._llvm_type_name(t) for t in grounded.params],
                ),
                grounded.c_symbol or grounded.name,
            )
        self._declare_memory_externs()
        self._declare_list_externs()
        self._declare_dict_externs()
        self._declare_set_externs()
        self._declare_eh_externs()
        ll.Function(self._llvm_module, ll.FunctionType(self._void, []), "cy_panic_null_ref")

    def _declare_memory_externs(self) -> None:
        ll.Function(self._llvm_module, ll.FunctionType(ll.PointerType(self._int64), [self._int64]), "malloc")
        ll.Function(self._llvm_module, ll.FunctionType(ll.PointerType(self._int8), [self._int64, self._int64]), "cy_alloc")
        ll.Function(self._llvm_module, ll.FunctionType(self._void, [ll.PointerType(self._int8)]), "cy_dealloc")
        ll.Function(
            self._llvm_module,
            ll.FunctionType(
                ll.PointerType(self._int8),
                [
                    ll.PointerType(self._type_object_owned_result_type),
                    ll.PointerType(self._type_object_result_layout_descriptor_type),
                ],
            ),
            TYPE_OBJECT_OWNED_RESULT_ALLOC_SYMBOL,
        )
        ll.Function(
            self._llvm_module,
            ll.FunctionType(self._void, [ll.PointerType(self._type_object_owned_result_type)]),
            TYPE_OBJECT_OWNED_RESULT_DESTROY_SYMBOL,
        )

    def _declare_list_externs(self) -> None:
        ll.Function(self._llvm_module, ll.FunctionType(ll.PointerType(self._int8), [self._int64]), "cy_list_create")
        ll.Function(self._llvm_module, ll.FunctionType(self._void, [ll.PointerType(self._int8)]), "cy_list_free")
        ll.Function(
            self._llvm_module,
            ll.FunctionType(self._void, [ll.PointerType(self._int8), ll.PointerType(self._int8)]),
            "cy_list_append",
        )
        ll.Function(
            self._llvm_module,
            ll.FunctionType(ll.PointerType(self._int8), [ll.PointerType(self._int8), self._int64]),
            "cy_list_get_ref",
        )
        ll.Function(self._llvm_module, ll.FunctionType(self._int64, [ll.PointerType(self._int8)]), "cy_list_len")
        ll.Function(
            self._llvm_module,
            ll.FunctionType(
                ll.PointerType(self._int8),
                [
                    ll.PointerType(self._int8),
                    self._int64,
                    self._int64,
                    self._int64,
                    self._int64,
                    self._int64,
                ],
            ),
            "cy_list_slice",
        )
        ll.Function(
            self._llvm_module,
            ll.FunctionType(
                self._void,
                [
                    ll.PointerType(self._int8),
                    self._int64,
                    self._int64,
                    self._int64,
                    self._int64,
                    self._int64,
                    ll.PointerType(self._int8),
                ],
            ),
            "cy_list_set_slice",
        )

    def _declare_dict_externs(self) -> None:
        i8_ptr = ll.PointerType(self._int8)
        hash_fn = ll.PointerType(ll.FunctionType(self._int64, [i8_ptr]))
        eq_fn = ll.PointerType(ll.FunctionType(self._int64, [i8_ptr, i8_ptr]))
        dtor_fn = ll.PointerType(ll.FunctionType(self._void, [i8_ptr]))
        ll.Function(self._llvm_module, ll.FunctionType(i8_ptr, [self._int64, self._int64, self._int64, hash_fn, eq_fn, dtor_fn]), "cy_dict_create")
        ll.Function(self._llvm_module, ll.FunctionType(self._void, [i8_ptr]), "cy_dict_free")
        ll.Function(self._llvm_module, ll.FunctionType(self._void, [i8_ptr, i8_ptr, i8_ptr]), "cy_dict_set")
        ll.Function(self._llvm_module, ll.FunctionType(i8_ptr, [i8_ptr, i8_ptr]), "cy_dict_get_ref")
        ll.Function(self._llvm_module, ll.FunctionType(i8_ptr, [i8_ptr, self._int64]), "cy_dict_key_ref")
        ll.Function(self._llvm_module, ll.FunctionType(i8_ptr, [i8_ptr, self._int64]), "cy_dict_value_ref")
        ll.Function(self._llvm_module, ll.FunctionType(self._int64, [i8_ptr, i8_ptr]), "cy_dict_contains")
        ll.Function(self._llvm_module, ll.FunctionType(self._int64, [i8_ptr, i8_ptr]), "cy_dict_remove")
        ll.Function(self._llvm_module, ll.FunctionType(self._int64, [i8_ptr]), "cy_dict_len")

    def _declare_set_externs(self) -> None:
        i8_ptr = ll.PointerType(self._int8)
        hash_fn = ll.PointerType(ll.FunctionType(self._int64, [i8_ptr]))
        eq_fn = ll.PointerType(ll.FunctionType(self._int64, [i8_ptr, i8_ptr]))
        dtor_fn = ll.PointerType(ll.FunctionType(self._void, [i8_ptr]))
        ll.Function(self._llvm_module, ll.FunctionType(i8_ptr, [self._int64, self._int64, hash_fn, eq_fn, dtor_fn]), "cy_set_create")
        ll.Function(self._llvm_module, ll.FunctionType(self._void, [i8_ptr]), "cy_set_free")
        ll.Function(self._llvm_module, ll.FunctionType(self._void, [i8_ptr, i8_ptr]), "cy_set_add")
        ll.Function(self._llvm_module, ll.FunctionType(i8_ptr, [i8_ptr, self._int64]), "cy_set_elem_ref")
        ll.Function(self._llvm_module, ll.FunctionType(self._int64, [i8_ptr, i8_ptr]), "cy_set_contains")
        ll.Function(self._llvm_module, ll.FunctionType(self._int64, [i8_ptr, i8_ptr]), "cy_set_remove")
        ll.Function(self._llvm_module, ll.FunctionType(self._int64, [i8_ptr]), "cy_set_len")

    def _declare_eh_externs(self) -> None:
        i8_ptr = ll.PointerType(self._int8)
        ll.Function(self._llvm_module, ll.FunctionType(self._void, [i8_ptr]), EH_THROW_SYMBOL)
        ll.Function(self._llvm_module, ll.FunctionType(self._void, [i8_ptr]), EH_RETHROW_SYMBOL)
        ll.Function(self._llvm_module, ll.FunctionType(i8_ptr, [i8_ptr]), EH_BEGIN_CATCH_SYMBOL)
        ll.Function(self._llvm_module, ll.FunctionType(self._void, []), EH_END_CATCH_SYMBOL)
        ll.Function(self._llvm_module, ll.FunctionType(self._int64, [i8_ptr]), EH_CAUGHT_EXCEPTION_TYPE_ID_SYMBOL)
        ll.Function(self._llvm_module, ll.FunctionType(i8_ptr, [i8_ptr]), EH_CAUGHT_EXCEPTION_MESSAGE_PTR_SYMBOL)
        ll.Function(self._llvm_module, ll.FunctionType(self._int64, [i8_ptr]), EH_CAUGHT_EXCEPTION_MESSAGE_LEN_SYMBOL)
        ll.Function(self._llvm_module, ll.FunctionType(i8_ptr, [i8_ptr]), EH_CAUGHT_EXCEPTION_PAYLOAD_SYMBOL)
