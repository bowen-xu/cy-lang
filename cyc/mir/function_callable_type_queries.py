"""Type queries for function callable storage."""

from __future__ import annotations

__all__: list[str] = ["FunctionCallableTypeQueryMixin"]

from cyc.hir.nodes import (
    HirDictType,
    HirFunction,
    HirFuncType,
    HirListType,
    HirSetType,
    HirTupleType,
    HirType,
    HirVrefType,
)
from cyc.hir.type_identity import std_container_legacy_type_view
from cyc.mir.function_host import FunctionLoweringHost


class FunctionCallableTypeQueryMixin:
    """Encapsulate MIR lowering behavior related to callable_storage_analysis."""

    def _type_is_top_level_callable_list(
        self: FunctionLoweringHost, typ: HirType | None
    ) -> bool:
        return self._type_has_top_level_callable_storage_kind(typ, "list")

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
        typ = std_container_legacy_type_view(self._canonical_type(typ), self._classes)
        return isinstance(typ, HirListType) and (
            isinstance(self._canonical_type(typ.inner), HirVrefType)
            or self._type_is_vref_tuple(typ.inner)
        )

    def _type_is_top_level_vref_dict_value(
        self: FunctionLoweringHost, typ: HirType | None
    ) -> bool:
        typ = std_container_legacy_type_view(self._canonical_type(typ), self._classes)
        return (
            isinstance(typ, HirDictType)
            and (
                isinstance(self._canonical_type(typ.value), HirVrefType)
                or self._type_is_vref_tuple(typ.value)
            )
            and not self._type_contains_explicit_dynamic_exception_abi(typ.key)
        )

    def _type_is_clean_vref_storage_container(
        self: FunctionLoweringHost, typ: HirType | None
    ) -> bool:
        typ = std_container_legacy_type_view(self._canonical_type(typ), self._classes)
        if isinstance(typ, HirListType):
            return self._type_contains_clean_vref_receiver_storage(typ.inner)
        if isinstance(typ, HirDictType):
            return not self._type_contains_explicit_dynamic_exception_abi(
                typ.key
            ) and self._type_contains_clean_vref_receiver_storage(typ.value)
        return False

    def _type_is_top_level_callable_dict_value(
        self: FunctionLoweringHost, typ: HirType | None
    ) -> bool:
        typ = std_container_legacy_type_view(self._canonical_type(typ), self._classes)
        return (
            isinstance(typ, HirDictType)
            and self._type_has_top_level_callable_storage_kind(typ, "dict_value")
            and not self._type_contains_explicit_dynamic_exception_abi(typ.key)
        )

    def _set_elem_callable_abi_for_clean_signature(
        self: FunctionLoweringHost, typ: HirType | None
    ) -> str | None:
        typ = std_container_legacy_type_view(self._canonical_type(typ), self._classes)
        if isinstance(typ, HirSetType) and isinstance(
            self._canonical_type(typ.inner), HirFuncType
        ):
            return "clean"
        return None

    def _type_is_top_level_callable_set(
        self: FunctionLoweringHost, typ: HirType | None
    ) -> bool:
        return self._type_has_top_level_callable_storage_kind(typ, "set")

    def _clean_callable_list_param_names(
        self: FunctionLoweringHost, func: HirFunction | None
    ) -> set[str]:
        if not isinstance(func, HirFunction):
            return set()
        by_ref_ids = {id(captured) for captured in (func).captured_by_ref}
        return {
            decl.name
            for decl in [
                *(func).params,
                *(
                    captured
                    for captured in (func).captured_vars
                    if id(captured) not in by_ref_ids
                ),
            ]
            if self._type_is_top_level_callable_list(
                decl.type_annotation or (decl).resolved_type
            )
        }

    def _clean_callable_dict_param_names(
        self: FunctionLoweringHost, func: HirFunction | None
    ) -> set[str]:
        if not isinstance(func, HirFunction):
            return set()
        by_ref_ids = {id(captured) for captured in (func).captured_by_ref}
        return {
            decl.name
            for decl in [
                *(func).params,
                *(
                    captured
                    for captured in (func).captured_vars
                    if id(captured) not in by_ref_ids
                ),
            ]
            if self._type_is_top_level_callable_dict_value(
                decl.type_annotation or (decl).resolved_type
            )
        }

    def _clean_callable_set_param_names(
        self: FunctionLoweringHost, func: HirFunction | None
    ) -> set[str]:
        if not isinstance(func, HirFunction):
            return set()
        by_ref_ids = {id(captured) for captured in (func).captured_by_ref}
        return {
            decl.name
            for decl in [
                *(func).params,
                *(
                    captured
                    for captured in (func).captured_vars
                    if id(captured) not in by_ref_ids
                ),
            ]
            if self._type_is_top_level_callable_set(
                decl.type_annotation or (decl).resolved_type
            )
        }

    def _clean_callable_tuple_param_names(
        self: FunctionLoweringHost, func: HirFunction | None
    ) -> set[str]:
        if not isinstance(func, HirFunction):
            return set()
        by_ref_ids = {id(captured) for captured in (func).captured_by_ref}
        return {
            decl.name
            for decl in [
                *(func).params,
                *(
                    captured
                    for captured in (func).captured_vars
                    if id(captured) not in by_ref_ids
                ),
            ]
            if self._type_is_top_level_callable_tuple(
                decl.type_annotation or (decl).resolved_type
            )
        }

    def _clean_callable_array_param_names(
        self: FunctionLoweringHost, func: HirFunction | None
    ) -> set[str]:
        if not isinstance(func, HirFunction):
            return set()
        by_ref_ids = {id(captured) for captured in (func).captured_by_ref}
        return {
            decl.name
            for decl in [
                *(func).params,
                *(
                    captured
                    for captured in (func).captured_vars
                    if id(captured) not in by_ref_ids
                ),
            ]
            if self._type_is_top_level_callable_array(
                decl.type_annotation or (decl).resolved_type
            )
        }
