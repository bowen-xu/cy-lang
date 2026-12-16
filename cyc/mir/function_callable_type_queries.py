"""Type queries for function callable storage."""

from __future__ import annotations

__all__: list[str] = ["FunctionCallableTypeQueryMixin"]

from cyc.hir.nodes import (
    HirFunction,
    HirTupleType,
    HirType,
    HirVrefType,
)
from cyc.hir.type_identity import std_container_type_args
from cyc.mir.function_host import FunctionLoweringHost


class FunctionCallableTypeQueryMixin:
    """Encapsulate MIR lowering behavior related to callable_storage_analysis."""

    def _type_is_top_level_callable_list(
        self: FunctionLoweringHost, typ: HirType | None
    ) -> bool:
        typ = self._canonical_type(typ)
        list_args = std_container_type_args(typ, self._classes, "list")
        return (
            list_args is not None
            and len(list_args) == 1
            and self._type_has_clean_callable_storage(typ)
        )

    def _type_is_top_level_callable_tuple(
        self: FunctionLoweringHost, typ: HirType | None
    ) -> bool:
        return self._type_has_top_level_callable_storage_kind(typ, "tuple")

    def _type_is_top_level_callable_array(
        self: FunctionLoweringHost, typ: HirType | None
    ) -> bool:
        return self._type_has_top_level_callable_storage_kind(typ, "array")

    def _type_is_top_level_vref_tuple(
        self: FunctionLoweringHost, typ: HirType | None
    ) -> bool:
        return self._type_is_vref_tuple(typ)

    def _type_is_vref_tuple(self: FunctionLoweringHost, typ: HirType | None) -> bool:
        typ = self._canonical_type(typ)
        return (
            isinstance(typ, HirTupleType)
            and bool(typ.elements)
            and all(
                isinstance(self._canonical_type(element), HirVrefType)
                for element in typ.elements
            )
        )

    def _type_is_top_level_vref_list(
        self: FunctionLoweringHost, typ: HirType | None
    ) -> bool:
        list_args = std_container_type_args(
            self._canonical_type(typ), self._classes, "list"
        )
        if list_args is None or len(list_args) != 1:
            return False
        inner = self._canonical_type(list_args[0])
        return isinstance(inner, HirVrefType) or self._type_is_vref_tuple(inner)

    def _type_is_top_level_vref_dict_value(
        self: FunctionLoweringHost, typ: HirType | None
    ) -> bool:
        dict_args = std_container_type_args(
            self._canonical_type(typ), self._classes, "dict"
        )
        if dict_args is None or len(dict_args) != 2:
            return False
        key_type, val_type = dict_args
        canonical_val = self._canonical_type(val_type)
        return (
            isinstance(canonical_val, HirVrefType)
            or self._type_is_vref_tuple(canonical_val)
        ) and not self._type_contains_explicit_dynamic_exception_abi(key_type)

    def _type_is_clean_vref_storage_container(
        self: FunctionLoweringHost, typ: HirType | None
    ) -> bool:
        canonical = self._canonical_type(typ)
        list_args = std_container_type_args(canonical, self._classes, "list")
        if list_args is not None and len(list_args) == 1:
            return self._type_contains_clean_vref_receiver_storage(list_args[0])
        dict_args = std_container_type_args(canonical, self._classes, "dict")
        if dict_args is not None and len(dict_args) == 2:
            return not self._type_contains_explicit_dynamic_exception_abi(
                dict_args[0]
            ) and self._type_contains_clean_vref_receiver_storage(dict_args[1])
        return False

    def _type_is_top_level_callable_dict_value(
        self: FunctionLoweringHost, typ: HirType | None
    ) -> bool:
        dict_args = std_container_type_args(
            self._canonical_type(typ), self._classes, "dict"
        )
        if dict_args is None or len(dict_args) != 2:
            return False
        key_type, val_type = dict_args
        return self._type_has_clean_callable_storage(
            val_type
        ) and not self._type_contains_explicit_dynamic_exception_abi(key_type)

    def _type_is_top_level_callable_set(
        self: FunctionLoweringHost, typ: HirType | None
    ) -> bool:
        typ = self._canonical_type(typ)
        set_args = std_container_type_args(typ, self._classes, "set")
        return (
            set_args is not None
            and len(set_args) == 1
            and self._type_has_clean_callable_storage(typ)
        )

    def _clean_callable_list_param_names(
        self: FunctionLoweringHost, func: HirFunction | None
    ) -> set[str]:
        if not isinstance(func, HirFunction):
            return set()
        by_ref_ids = {id(captured) for captured in func.captured_by_ref}
        return {
            decl.name
            for decl in [
                *func.params,
                *(
                    captured
                    for captured in func.captured_vars
                    if id(captured) not in by_ref_ids
                ),
            ]
            if self._type_is_top_level_callable_list(
                decl.type_annotation or decl.resolved_type
            )
        }

    def _clean_callable_dict_param_names(
        self: FunctionLoweringHost, func: HirFunction | None
    ) -> set[str]:
        if not isinstance(func, HirFunction):
            return set()
        by_ref_ids = {id(captured) for captured in func.captured_by_ref}
        return {
            decl.name
            for decl in [
                *func.params,
                *(
                    captured
                    for captured in func.captured_vars
                    if id(captured) not in by_ref_ids
                ),
            ]
            if self._type_is_top_level_callable_dict_value(
                decl.type_annotation or decl.resolved_type
            )
        }

    def _clean_callable_set_param_names(
        self: FunctionLoweringHost, func: HirFunction | None
    ) -> set[str]:
        if not isinstance(func, HirFunction):
            return set()
        by_ref_ids = {id(captured) for captured in func.captured_by_ref}
        return {
            decl.name
            for decl in [
                *func.params,
                *(
                    captured
                    for captured in func.captured_vars
                    if id(captured) not in by_ref_ids
                ),
            ]
            if self._type_is_top_level_callable_set(
                decl.type_annotation or decl.resolved_type
            )
        }

    def _clean_callable_tuple_param_names(
        self: FunctionLoweringHost, func: HirFunction | None
    ) -> set[str]:
        if not isinstance(func, HirFunction):
            return set()
        by_ref_ids = {id(captured) for captured in func.captured_by_ref}
        return {
            decl.name
            for decl in [
                *func.params,
                *(
                    captured
                    for captured in func.captured_vars
                    if id(captured) not in by_ref_ids
                ),
            ]
            if self._type_is_top_level_callable_tuple(
                decl.type_annotation or decl.resolved_type
            )
        }

    def _clean_callable_array_param_names(
        self: FunctionLoweringHost, func: HirFunction | None
    ) -> set[str]:
        if not isinstance(func, HirFunction):
            return set()
        by_ref_ids = {id(captured) for captured in func.captured_by_ref}
        return {
            decl.name
            for decl in [
                *func.params,
                *(
                    captured
                    for captured in func.captured_vars
                    if id(captured) not in by_ref_ids
                ),
            ]
            if self._type_is_top_level_callable_array(
                decl.type_annotation or decl.resolved_type
            )
        }
