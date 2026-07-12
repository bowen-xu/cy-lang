"""Function lowering 的 callable_storage_analysis 职责分片 10。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.functions import (
    HirDictType,
    HirFuncType,
    HirFunction,
    HirListType,
    HirSetType,
    HirTupleType,
    HirType,
    HirVrefType,
)

class _FunctionLoweringCallableStorageAnalysis10:
    """封装 callable_storage_analysis 相关的 MIR lowering 行为。"""

    def _type_is_top_level_callable_list(self, typ: HirType | None) -> bool:
        return self._type_has_top_level_callable_storage_kind(typ, "list")

    def _type_is_top_level_callable_tuple(self, typ: HirType | None) -> bool:
        return self._type_has_top_level_callable_storage_kind(typ, "tuple")

    def _type_is_top_level_callable_array(self, typ: HirType | None) -> bool:
        return self._type_has_top_level_callable_storage_kind(typ, "array")

    def _type_is_top_level_vref_tuple(self, typ: HirType | None) -> bool:
        return self._type_is_vref_tuple(typ)

    def _type_is_vref_tuple(self, typ: HirType | None) -> bool:
        typ = self._canonical_type(typ)
        return isinstance(typ, HirTupleType) and bool(typ.elements) and all(
            isinstance(self._canonical_type(element), HirVrefType)
            for element in typ.elements
        )

    def _type_is_top_level_vref_list(self, typ: HirType | None) -> bool:
        typ = self._canonical_type(typ)
        return isinstance(typ, HirListType) and (
            isinstance(self._canonical_type(typ.inner), HirVrefType)
            or self._type_is_vref_tuple(typ.inner)
        )

    def _type_is_top_level_vref_dict_value(self, typ: HirType | None) -> bool:
        typ = self._canonical_type(typ)
        return (
            isinstance(typ, HirDictType)
            and (
                isinstance(self._canonical_type(typ.value), HirVrefType)
                or self._type_is_vref_tuple(typ.value)
            )
            and not self._type_contains_explicit_dynamic_exception_abi(typ.key)
        )

    def _type_is_clean_vref_storage_container(self, typ: HirType | None) -> bool:
        typ = self._canonical_type(typ)
        if isinstance(typ, HirListType):
            return self._type_contains_clean_vref_receiver_storage(typ.inner)
        if isinstance(typ, HirDictType):
            return (
                not self._type_contains_explicit_dynamic_exception_abi(typ.key)
                and self._type_contains_clean_vref_receiver_storage(typ.value)
            )
        return False

    def _type_is_top_level_callable_dict_value(self, typ: HirType | None) -> bool:
        typ = self._canonical_type(typ)
        return (
            isinstance(typ, HirDictType)
            and self._type_has_top_level_callable_storage_kind(typ, "dict_value")
            and not self._type_contains_explicit_dynamic_exception_abi(typ.key)
        )

    def _set_elem_callable_abi_for_clean_signature(self, typ: HirType | None) -> str | None:
        typ = self._canonical_type(typ)
        if isinstance(typ, HirSetType) and isinstance(self._canonical_type(typ.inner), HirFuncType):
            return "clean"
        return None

    def _type_is_top_level_callable_set(self, typ: HirType | None) -> bool:
        return self._type_has_top_level_callable_storage_kind(typ, "set")

    def _clean_callable_list_param_names(self, func: HirFunction | None) -> set[str]:
        if not isinstance(func, HirFunction):
            return set()
        by_ref_ids = {id(captured) for captured in getattr(func, "captured_by_ref", [])}
        return {
            decl.name
            for decl in [
                *getattr(func, "params", []),
                *(
                    captured
                    for captured in getattr(func, "captured_vars", [])
                    if id(captured) not in by_ref_ids
                ),
            ]
            if self._type_is_top_level_callable_list(decl.type_annotation or getattr(decl, "resolved_type", None))
        }

    def _clean_callable_dict_param_names(self, func: HirFunction | None) -> set[str]:
        if not isinstance(func, HirFunction):
            return set()
        by_ref_ids = {id(captured) for captured in getattr(func, "captured_by_ref", [])}
        return {
            decl.name
            for decl in [
                *getattr(func, "params", []),
                *(
                    captured
                    for captured in getattr(func, "captured_vars", [])
                    if id(captured) not in by_ref_ids
                ),
            ]
            if self._type_is_top_level_callable_dict_value(decl.type_annotation or getattr(decl, "resolved_type", None))
        }

    def _clean_callable_set_param_names(self, func: HirFunction | None) -> set[str]:
        if not isinstance(func, HirFunction):
            return set()
        by_ref_ids = {id(captured) for captured in getattr(func, "captured_by_ref", [])}
        return {
            decl.name
            for decl in [
                *getattr(func, "params", []),
                *(
                    captured
                    for captured in getattr(func, "captured_vars", [])
                    if id(captured) not in by_ref_ids
                ),
            ]
            if self._type_is_top_level_callable_set(decl.type_annotation or getattr(decl, "resolved_type", None))
        }

    def _clean_callable_tuple_param_names(self, func: HirFunction | None) -> set[str]:
        if not isinstance(func, HirFunction):
            return set()
        by_ref_ids = {id(captured) for captured in getattr(func, "captured_by_ref", [])}
        return {
            decl.name
            for decl in [
                *getattr(func, "params", []),
                *(
                    captured
                    for captured in getattr(func, "captured_vars", [])
                    if id(captured) not in by_ref_ids
                ),
            ]
            if self._type_is_top_level_callable_tuple(decl.type_annotation or getattr(decl, "resolved_type", None))
        }

    def _clean_callable_array_param_names(self, func: HirFunction | None) -> set[str]:
        if not isinstance(func, HirFunction):
            return set()
        by_ref_ids = {id(captured) for captured in getattr(func, "captured_by_ref", [])}
        return {
            decl.name
            for decl in [
                *getattr(func, "params", []),
                *(
                    captured
                    for captured in getattr(func, "captured_vars", [])
                    if id(captured) not in by_ref_ids
                ),
            ]
            if self._type_is_top_level_callable_array(decl.type_annotation or getattr(decl, "resolved_type", None))
        }
