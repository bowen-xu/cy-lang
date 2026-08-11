"""Expression helper 的 result_storage 职责分片 1。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.expr_utils import (
    HirArrayType,
    HirCrefType,
    HirDictType,
    HirExpression,
    HirFuncType,
    HirFunction,
    HirListType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
    MirVar,
    _CALLABLE_STORAGE_METADATA_FIELDS,
    clean_callable_storage_abi_for_type,
    project_callable_storage_fields_for_abi,
)

class _ExpressionHelperResultStorage01:
    """封装 result_storage 相关的 MIR helper。"""

    def _mark_callable_result_storage_abi(
        self,
        result: MirVar,
        result_type: HirType | None,
        *,
        returns_clean_callable: bool = False,
        returns_clean_list: bool = False,
        returns_clean_dict: bool = False,
        returns_clean_set: bool = False,
        returns_clean_tuple: bool = False,
        returns_clean_array: bool = False,
    ) -> None:
        result_type = self._canonical_type(result_type)
        if isinstance(result_type, HirFuncType):
            result.mark_callable_environment_owned(True)
            if returns_clean_callable:
                result.callable_abi = "clean"
            return
        if isinstance(result_type, HirListType):
            result._list_owned = True
            if returns_clean_list:
                self._mark_clean_callable_list_storage_abi(result, result_type)
            return
        if isinstance(result_type, HirDictType):
            result._dict_owned = True
            if returns_clean_dict:
                self._mark_clean_callable_dict_storage_abi(result, result_type)
            return
        if isinstance(result_type, HirSetType):
            result._set_owned = True
            if returns_clean_set:
                self._mark_clean_callable_set_storage_abi(result, result_type)
            return
        if isinstance(result_type, HirTupleType):
            if returns_clean_tuple:
                self._mark_clean_callable_tuple_storage_abi(result, result_type)
            if self._tuple_needs_cleanup(result_type):
                result.mark_tuple_environment_owned(True)
            return
        if isinstance(result_type, HirArrayType):
            if returns_clean_array:
                self._mark_clean_callable_storage_abi(result, result_type)
            return
        if self._tuple_needs_cleanup(result_type):
            result.mark_tuple_environment_owned(True)

    def _mark_callable_result_storage_abi_from_function(
        self,
        result: MirVar,
        result_type: HirType | None,
        func: HirFunction | None,
    ) -> None:
        if not isinstance(func, HirFunction):
            return
        result_type = self._canonical_type(result_type)
        self._mark_callable_result_storage_abi(
            result,
            result_type,
            returns_clean_callable=isinstance(result_type, HirFuncType)
            and self._function_returns_clean_callable_value(func),
            returns_clean_list=isinstance(result_type, HirListType)
            and self._function_returns_clean_callable_list_value(func),
            returns_clean_dict=isinstance(result_type, HirDictType)
            and self._function_returns_clean_callable_dict_value(func),
            returns_clean_set=isinstance(result_type, HirSetType)
            and self._function_returns_clean_callable_set_value(func),
            returns_clean_tuple=isinstance(result_type, HirTupleType)
            and self._function_returns_clean_callable_tuple_value(func),
            returns_clean_array=isinstance(result_type, HirArrayType)
            and self._function_returns_clean_callable_array_value(func),
        )
        self._mark_ref_inner_callable_result_storage_abi_from_functions(result, result_type, [func])

    def _mark_callable_result_storage_abi_from_functions(
        self,
        result: MirVar,
        result_type: HirType | None,
        funcs: list[HirFunction],
    ) -> None:
        result_type = self._canonical_type(result_type)
        has_funcs = bool(funcs)
        self._mark_callable_result_storage_abi(
            result,
            result_type,
            returns_clean_callable=isinstance(result_type, HirFuncType)
            and has_funcs
            and all(self._function_returns_clean_callable_value(func) for func in funcs),
            returns_clean_list=isinstance(result_type, HirListType)
            and has_funcs
            and all(self._function_returns_clean_callable_list_value(func) for func in funcs),
            returns_clean_dict=isinstance(result_type, HirDictType)
            and has_funcs
            and all(self._function_returns_clean_callable_dict_value(func) for func in funcs),
            returns_clean_set=isinstance(result_type, HirSetType)
            and has_funcs
            and all(self._function_returns_clean_callable_set_value(func) for func in funcs),
            returns_clean_tuple=isinstance(result_type, HirTupleType)
            and has_funcs
            and all(self._function_returns_clean_callable_tuple_value(func) for func in funcs),
            returns_clean_array=isinstance(result_type, HirArrayType)
            and has_funcs
            and all(self._function_returns_clean_callable_array_value(func) for func in funcs),
        )
        self._mark_ref_inner_callable_result_storage_abi_from_functions(result, result_type, funcs)

    def _mark_ref_inner_callable_result_storage_abi_from_functions(
        self,
        result: MirVar,
        result_type: HirType | None,
        funcs: list[HirFunction],
    ) -> None:
        result_type = self._canonical_type(result_type)
        if not funcs or not isinstance(result_type, (HirRefType, HirCrefType)):
            return
        if not all(self._function_returns_clean_ref_callable_storage_value(func) for func in funcs):
            return
        ref_storage_abi = self._callable_storage_abi_for_clean_signature(result_type.inner)
        if ref_storage_abi is None:
            return
        projected = project_callable_storage_fields_for_abi(
            self._callable_storage_abi_for_clean_signature(result_type)
        )
        result.ref_inner_callable_storage_abi = ref_storage_abi
        self._apply_projected_callable_storage_metadata(result, result_type, projected)

    def _mark_clean_callable_list_storage_abi(self, result: MirVar, list_type: HirListType) -> None:
        self._mark_clean_callable_storage_abi(result, list_type)

    def _mark_clean_callable_dict_storage_abi(self, result: MirVar, dict_type: HirDictType) -> None:
        self._mark_clean_callable_storage_abi(result, dict_type)

    def _mark_clean_callable_set_storage_abi(self, result: MirVar, set_type: HirSetType) -> None:
        self._mark_clean_callable_storage_abi(result, set_type)

    def _mark_clean_callable_tuple_storage_abi(self, result: MirVar, tuple_type: HirTupleType) -> None:
        self._mark_clean_callable_storage_abi(result, tuple_type)

    def _mark_clean_callable_storage_abi(self, result: MirVar, typ: HirType | None) -> None:
        typ = self._canonical_type(typ)
        callable_storage_abi = self._callable_storage_abi_for_clean_signature(typ)
        result.callable_storage_abi = callable_storage_abi
        self._apply_projected_callable_storage_metadata(
            result,
            typ,
            project_callable_storage_fields_for_abi(callable_storage_abi),
        )
        if isinstance(typ, HirTupleType):
            tuple_ref_inner_abis = self._tuple_type_ref_inner_callable_abis_for_clean_signature(typ)
            if tuple_ref_inner_abis is not None:
                result.tuple_elem_ref_inner_callable_abis = tuple_ref_inner_abis

    def _callable_storage_abi_for_clean_signature(self, typ: HirType | None):
        return clean_callable_storage_abi_for_type(typ, canonical_type=self._canonical_type)

    def _mark_ref_inner_clean_callable_storage_abi(self, result: MirVar, ref_type: HirType | None) -> None:
        ref_type = self._canonical_type(ref_type)
        if not isinstance(ref_type, (HirRefType, HirCrefType)):
            return
        inner_type = self._canonical_type(ref_type.inner)
        callable_storage_abi = self._callable_storage_abi_for_clean_signature(inner_type)
        if callable_storage_abi is None:
            return
        result.ref_inner_callable_storage_abi = callable_storage_abi
        projected = project_callable_storage_fields_for_abi(
            self._callable_storage_abi_for_clean_signature(ref_type)
        )
        self._apply_projected_callable_storage_metadata(result, ref_type, projected)

    def _apply_ref_inner_callable_storage_abi(self, target: MirVar, target_type: HirType | None, ref_var: MirVar) -> None:
        callable_storage_abi = getattr(ref_var, "ref_inner_callable_storage_abi", None)
        if callable_storage_abi is None:
            return
        target.callable_storage_abi = callable_storage_abi
        projected = project_callable_storage_fields_for_abi(callable_storage_abi)
        self._apply_projected_callable_storage_metadata(target, target_type, projected)

    def _type_can_use_clean_callable_storage_context(self, typ: HirType | None) -> bool:
        typ = self._canonical_type(typ)
        return (
            isinstance(typ, HirFuncType)
            or self._callable_storage_abi_for_clean_signature(typ) is not None
            or self._tuple_type_ref_inner_callable_abis_for_clean_signature(typ) is not None
        )

    def _tuple_type_ref_inner_callable_abis_for_clean_signature(
        self,
        tuple_type: HirType | None,
    ) -> tuple[str | None, ...] | None:
        tuple_type = self._canonical_type(tuple_type)
        if not isinstance(tuple_type, HirTupleType):
            return None
        values: list[str | None] = []
        for elem_type in tuple_type.elements:
            elem_type = self._canonical_type(elem_type)
            if (
                isinstance(elem_type, (HirRefType, HirCrefType))
                and isinstance(self._canonical_type(elem_type.inner), HirFuncType)
            ):
                values.append("clean")
            else:
                values.append(None)
        result = tuple(values)
        return result if any(value is not None for value in result) else None

    def _copy_callable_storage_abi(self, target: MirVar, source: MirVar | None) -> None:
        if source is None:
            return
        for field in _CALLABLE_STORAGE_METADATA_FIELDS:
            setattr(target, field, getattr(source, field, None))

    def _copy_callable_storage_abi_preserving_existing(self, target: MirVar, source: MirVar | None) -> None:
        if source is None:
            return
        for field in _CALLABLE_STORAGE_METADATA_FIELDS:
            value = getattr(source, field, None)
            if value is not None:
                setattr(target, field, value)

    def _reject_clean_callable_to_legacy_slot_if_needed(
        self,
        alloc: MirVar,
        value: MirVar,
        source_expr: HirExpression | None = None,
        *,
        force_legacy_slot: bool = False,
    ) -> MirVar:
        alloc_type = self._canonical_type(getattr(alloc, "type", None))
        if not isinstance(alloc_type, HirFuncType):
            return value
        if getattr(alloc, "callable_abi", None) == "clean":
            return value
        source_is_clean = getattr(value, "callable_abi", None) == "clean"
        if not source_is_clean and hasattr(self, "_expr_is_clean_callable_value"):
            source_is_clean = bool(self._expr_is_clean_callable_value(source_expr))
        if not source_is_clean:
            return value
        value.callable_abi = "clean"
        if not force_legacy_slot:
            return value
        raise NotImplementedError(
            "clean callable value cannot be written into legacy callable storage; "
            "migrate the storage to clean callable ABI or reject this boundary before MIR lowering"
        )
