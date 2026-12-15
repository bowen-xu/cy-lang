"""Result storage ABI and ownership propagation for expression helpers."""

from __future__ import annotations

__all__: list[str] = ["ExpressionResultStorageMixin"]

from cyc.hir.nodes import (
    HirArrayType,
    HirCrefType,
    HirDictType,
    HirExpression,
    HirFunction,
    HirFuncType,
    HirListType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
)
from cyc.mir.callable_storage_abi import (
    CallableStorageAbi,
    clean_callable_storage_abi_for_type,
)
from cyc.mir.expression_contract import mir_hir_type
from cyc.mir.expression_helper_contract import callable_storage_metadata_for_abi
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.ir import MirVar


class ExpressionResultStorageMixin:
    """Encapsulate MIR helpers related to result_storage."""

    def _mark_callable_result_storage_abi(
        self: FunctionLoweringHost,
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
            result.mark_cleanup_resource_owned("list")
            if returns_clean_list:
                self._mark_clean_callable_list_storage_abi(result, result_type)
            return
        if isinstance(result_type, HirDictType):
            result.mark_cleanup_resource_owned("dict")
            if returns_clean_dict:
                self._mark_clean_callable_dict_storage_abi(result, result_type)
            return
        if isinstance(result_type, HirSetType):
            result.mark_cleanup_resource_owned("set")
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
            return
        if (
            self._is_list_iterator_type(result_type)
            or self._is_hash_iterator_type(result_type)
            or self._is_dict_view_iterator_type(result_type)
        ):
            result.mark_cleanup_resource_owned("iterator")
            return
        if self._class_name_from_type(result_type) is not None:
            result.mark_cleanup_resource_owned("class")

    def _mark_callable_result_storage_abi_from_function(
        self: FunctionLoweringHost,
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
        self._mark_ref_inner_callable_result_storage_abi_from_functions(
            result, result_type, [func]
        )

    def _mark_callable_result_storage_abi_from_functions(
        self: FunctionLoweringHost,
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
            and all(
                self._function_returns_clean_callable_value(func) for func in funcs
            ),
            returns_clean_list=isinstance(result_type, HirListType)
            and has_funcs
            and all(
                self._function_returns_clean_callable_list_value(func) for func in funcs
            ),
            returns_clean_dict=isinstance(result_type, HirDictType)
            and has_funcs
            and all(
                self._function_returns_clean_callable_dict_value(func) for func in funcs
            ),
            returns_clean_set=isinstance(result_type, HirSetType)
            and has_funcs
            and all(
                self._function_returns_clean_callable_set_value(func) for func in funcs
            ),
            returns_clean_tuple=isinstance(result_type, HirTupleType)
            and has_funcs
            and all(
                self._function_returns_clean_callable_tuple_value(func)
                for func in funcs
            ),
            returns_clean_array=isinstance(result_type, HirArrayType)
            and has_funcs
            and all(
                self._function_returns_clean_callable_array_value(func)
                for func in funcs
            ),
        )
        self._mark_ref_inner_callable_result_storage_abi_from_functions(
            result, result_type, funcs
        )

    def _mark_ref_inner_callable_result_storage_abi_from_functions(
        self: FunctionLoweringHost,
        result: MirVar,
        result_type: HirType | None,
        funcs: list[HirFunction],
    ) -> None:
        result_type = self._canonical_type(result_type)
        if not funcs or not isinstance(result_type, (HirRefType, HirCrefType)):
            return
        if not all(
            self._function_returns_clean_ref_callable_storage_value(func)
            for func in funcs
        ):
            return
        ref_storage_abi = self._callable_storage_abi_for_clean_signature(
            result_type.inner
        )
        if ref_storage_abi is None:
            return
        projected = callable_storage_metadata_for_abi(
            self._callable_storage_abi_for_clean_signature(result_type)
        )
        result.ref_inner_callable_storage_abi = ref_storage_abi
        self._apply_projected_callable_storage_metadata(result, result_type, projected)

    def _mark_clean_callable_list_storage_abi(
        self: FunctionLoweringHost, result: MirVar, list_type: HirListType
    ) -> None:
        self._mark_clean_callable_storage_abi(result, list_type)

    def _mark_clean_callable_dict_storage_abi(
        self: FunctionLoweringHost, result: MirVar, dict_type: HirDictType
    ) -> None:
        self._mark_clean_callable_storage_abi(result, dict_type)

    def _mark_clean_callable_set_storage_abi(
        self: FunctionLoweringHost, result: MirVar, set_type: HirSetType
    ) -> None:
        self._mark_clean_callable_storage_abi(result, set_type)

    def _mark_clean_callable_tuple_storage_abi(
        self: FunctionLoweringHost, result: MirVar, tuple_type: HirTupleType
    ) -> None:
        self._mark_clean_callable_storage_abi(result, tuple_type)

    def _mark_clean_callable_storage_abi(
        self: FunctionLoweringHost, result: MirVar, typ: HirType | None
    ) -> None:
        typ = self._canonical_type(typ)
        callable_storage_abi = self._callable_storage_abi_for_clean_signature(typ)
        result.callable_storage_abi = callable_storage_abi
        self._apply_projected_callable_storage_metadata(
            result,
            typ,
            callable_storage_metadata_for_abi(callable_storage_abi),
        )
        if isinstance(typ, HirTupleType):
            tuple_ref_inner_abis = (
                self._tuple_type_ref_inner_callable_abis_for_clean_signature(typ)
            )
            if tuple_ref_inner_abis is not None:
                result.tuple_elem_ref_inner_callable_abis = tuple_ref_inner_abis

    def _callable_storage_abi_for_clean_signature(
        self: FunctionLoweringHost,
        typ: HirType | None,
    ) -> CallableStorageAbi | None:
        return clean_callable_storage_abi_for_type(
            typ,
            canonical_type=lambda value: self._canonical_type(value),
            classes=getattr(self, "_classes", None),
        )

    def _mark_ref_inner_clean_callable_storage_abi(
        self: FunctionLoweringHost, result: MirVar, ref_type: HirType | None
    ) -> None:
        ref_type = self._canonical_type(ref_type)
        if not isinstance(ref_type, (HirRefType, HirCrefType)):
            return
        inner_type = self._canonical_type(ref_type.inner)
        callable_storage_abi = self._callable_storage_abi_for_clean_signature(
            inner_type
        )
        if callable_storage_abi is None:
            return
        result.ref_inner_callable_storage_abi = callable_storage_abi
        if (
            isinstance(inner_type, HirFuncType)
            and callable_storage_abi.kind == "callable"
        ):
            result.ref_inner_callable_abi = "clean"
        projected = callable_storage_metadata_for_abi(
            self._callable_storage_abi_for_clean_signature(ref_type)
        )
        self._apply_projected_callable_storage_metadata(result, ref_type, projected)

    def _apply_ref_inner_callable_storage_abi(
        self: FunctionLoweringHost,
        target: MirVar,
        target_type: HirType | None,
        ref_var: MirVar,
    ) -> None:
        callable_storage_abi = ref_var.ref_inner_callable_storage_abi
        if callable_storage_abi is None:
            return
        target.callable_storage_abi = callable_storage_abi
        if (
            isinstance(self._canonical_type(target_type), HirFuncType)
            and callable_storage_abi.kind == "callable"
        ):
            target.callable_abi = "clean"
        projected = callable_storage_metadata_for_abi(callable_storage_abi)
        self._apply_projected_callable_storage_metadata(target, target_type, projected)

    def _type_can_use_clean_callable_storage_context(
        self: FunctionLoweringHost, typ: HirType | None
    ) -> bool:
        typ = self._canonical_type(typ)
        return (
            isinstance(typ, HirFuncType)
            or self._callable_storage_abi_for_clean_signature(typ) is not None
            or self._tuple_type_ref_inner_callable_abis_for_clean_signature(typ)
            is not None
        )

    def _tuple_type_ref_inner_callable_abis_for_clean_signature(
        self: FunctionLoweringHost,
        typ: HirType | None,
    ) -> tuple[str | None, ...] | None:
        tuple_type = self._canonical_type(typ)
        if not isinstance(tuple_type, HirTupleType):
            return None
        values: list[str | None] = []
        for elem_type in tuple_type.elements:
            elem_type = self._canonical_type(elem_type)
            if isinstance(elem_type, (HirRefType, HirCrefType)) and isinstance(
                self._canonical_type(elem_type.inner), HirFuncType
            ):
                values.append("clean")
            else:
                values.append(None)
        result = tuple(values)
        return result if any(value is not None for value in result) else None

    def _copy_callable_storage_abi(
        self: FunctionLoweringHost,
        target: MirVar,
        source: MirVar | None,
    ) -> None:
        if source is None:
            return
        _copy_callable_storage_metadata(target, source, preserve_existing=False)

    def _copy_callable_storage_abi_preserving_existing(
        self: FunctionLoweringHost, target: MirVar, source: MirVar | None
    ) -> None:
        if source is None:
            return
        _copy_callable_storage_metadata(target, source, preserve_existing=True)

    def _reject_clean_callable_to_legacy_slot_if_needed(
        self: FunctionLoweringHost,
        alloc: MirVar,
        value: MirVar,
        source_expr: HirExpression | None = None,
        *,
        force_legacy_slot: bool = False,
    ) -> MirVar:
        alloc_type = self._canonical_type(mir_hir_type(alloc))
        if not isinstance(alloc_type, HirFuncType):
            return value
        if alloc.callable_abi == "clean":
            return value
        source_is_clean = value.callable_abi == "clean"
        if not source_is_clean:
            source_is_clean = bool(self._expr_is_clean_callable_value(source_expr))
        if not source_is_clean:
            return value
        value.callable_abi = "clean"
        if not force_legacy_slot:
            return value
        prefix = "clean callable value cannot be written into legacy callable storage"
        boundary_action = "migrate the storage or reject this boundary before MIR lowering"
        message = f"{prefix}; {boundary_action}"
        raise NotImplementedError(message)


def _copy_callable_storage_metadata(
    target: MirVar,
    source: MirVar,
    *,
    preserve_existing: bool,
) -> None:
    """Copy fixed callable storage compatibility fields still consumed by the backend."""

    target.callable_storage_abi = _selected_metadata_value(
        source.callable_storage_abi,
        target.callable_storage_abi,
        preserve_existing,
    )
    target.callable_abi = _selected_metadata_value(
        source.callable_abi, target.callable_abi, preserve_existing
    )
    target.legacy_callable_boundary = source.legacy_callable_boundary
    target.list_elem_callable_abi = _selected_metadata_value(
        source.list_elem_callable_abi, target.list_elem_callable_abi, preserve_existing
    )
    target.list_elem_list_elem_callable_abi = _selected_metadata_value(
        source.list_elem_list_elem_callable_abi,
        target.list_elem_list_elem_callable_abi,
        preserve_existing,
    )
    target.list_elem_tuple_elem_callable_abis = _selected_metadata_value(
        source.list_elem_tuple_elem_callable_abis,
        target.list_elem_tuple_elem_callable_abis,
        preserve_existing,
    )
    target.list_elem_tuple_elem_tuple_elem_callable_abis = _selected_metadata_value(
        source.list_elem_tuple_elem_tuple_elem_callable_abis,
        target.list_elem_tuple_elem_tuple_elem_callable_abis,
        preserve_existing,
    )
    target.list_elem_tuple_elem_list_elem_callable_abis = _selected_metadata_value(
        source.list_elem_tuple_elem_list_elem_callable_abis,
        target.list_elem_tuple_elem_list_elem_callable_abis,
        preserve_existing,
    )
    target.list_elem_tuple_elem_dict_value_callable_abis = _selected_metadata_value(
        source.list_elem_tuple_elem_dict_value_callable_abis,
        target.list_elem_tuple_elem_dict_value_callable_abis,
        preserve_existing,
    )
    target.list_elem_dict_value_callable_abi = _selected_metadata_value(
        source.list_elem_dict_value_callable_abi,
        target.list_elem_dict_value_callable_abi,
        preserve_existing,
    )
    target.list_elem_dict_value_list_elem_callable_abi = _selected_metadata_value(
        source.list_elem_dict_value_list_elem_callable_abi,
        target.list_elem_dict_value_list_elem_callable_abi,
        preserve_existing,
    )
    target.list_elem_dict_value_tuple_elem_callable_abis = _selected_metadata_value(
        source.list_elem_dict_value_tuple_elem_callable_abis,
        target.list_elem_dict_value_tuple_elem_callable_abis,
        preserve_existing,
    )
    target.list_elem_dict_value_tuple_elem_list_elem_callable_abis = (
        _selected_metadata_value(
            source.list_elem_dict_value_tuple_elem_list_elem_callable_abis,
            target.list_elem_dict_value_tuple_elem_list_elem_callable_abis,
            preserve_existing,
        )
    )
    target.list_elem_dict_value_tuple_elem_tuple_elem_callable_abis = (
        _selected_metadata_value(
            source.list_elem_dict_value_tuple_elem_tuple_elem_callable_abis,
            target.list_elem_dict_value_tuple_elem_tuple_elem_callable_abis,
            preserve_existing,
        )
    )
    target.list_elem_dict_value_tuple_elem_dict_value_callable_abis = (
        _selected_metadata_value(
            source.list_elem_dict_value_tuple_elem_dict_value_callable_abis,
            target.list_elem_dict_value_tuple_elem_dict_value_callable_abis,
            preserve_existing,
        )
    )
    _copy_set_storage_metadata(target, source, preserve_existing=preserve_existing)
    _copy_dict_tuple_ref_metadata(target, source, preserve_existing=preserve_existing)


def _copy_set_storage_metadata(
    target: MirVar,
    source: MirVar,
    *,
    preserve_existing: bool,
) -> None:
    """Copy fixed callable metadata for set storage."""

    target.set_elem_callable_abi = _selected_metadata_value(
        source.set_elem_callable_abi, target.set_elem_callable_abi, preserve_existing
    )
    target.set_elem_list_elem_callable_abi = _selected_metadata_value(
        source.set_elem_list_elem_callable_abi,
        target.set_elem_list_elem_callable_abi,
        preserve_existing,
    )
    target.set_elem_tuple_elem_callable_abis = _selected_metadata_value(
        source.set_elem_tuple_elem_callable_abis,
        target.set_elem_tuple_elem_callable_abis,
        preserve_existing,
    )
    target.set_elem_tuple_elem_tuple_elem_callable_abis = _selected_metadata_value(
        source.set_elem_tuple_elem_tuple_elem_callable_abis,
        target.set_elem_tuple_elem_tuple_elem_callable_abis,
        preserve_existing,
    )
    target.set_elem_tuple_elem_list_elem_callable_abis = _selected_metadata_value(
        source.set_elem_tuple_elem_list_elem_callable_abis,
        target.set_elem_tuple_elem_list_elem_callable_abis,
        preserve_existing,
    )
    target.set_elem_tuple_elem_dict_value_callable_abis = _selected_metadata_value(
        source.set_elem_tuple_elem_dict_value_callable_abis,
        target.set_elem_tuple_elem_dict_value_callable_abis,
        preserve_existing,
    )
    target.set_elem_dict_value_callable_abi = _selected_metadata_value(
        source.set_elem_dict_value_callable_abi,
        target.set_elem_dict_value_callable_abi,
        preserve_existing,
    )
    target.set_elem_dict_value_list_elem_callable_abi = _selected_metadata_value(
        source.set_elem_dict_value_list_elem_callable_abi,
        target.set_elem_dict_value_list_elem_callable_abi,
        preserve_existing,
    )
    target.set_elem_dict_value_tuple_elem_callable_abis = _selected_metadata_value(
        source.set_elem_dict_value_tuple_elem_callable_abis,
        target.set_elem_dict_value_tuple_elem_callable_abis,
        preserve_existing,
    )
    target.set_elem_dict_value_tuple_elem_list_elem_callable_abis = (
        _selected_metadata_value(
            source.set_elem_dict_value_tuple_elem_list_elem_callable_abis,
            target.set_elem_dict_value_tuple_elem_list_elem_callable_abis,
            preserve_existing,
        )
    )
    target.set_elem_dict_value_tuple_elem_tuple_elem_callable_abis = (
        _selected_metadata_value(
            source.set_elem_dict_value_tuple_elem_tuple_elem_callable_abis,
            target.set_elem_dict_value_tuple_elem_tuple_elem_callable_abis,
            preserve_existing,
        )
    )
    target.set_elem_dict_value_tuple_elem_dict_value_callable_abis = (
        _selected_metadata_value(
            source.set_elem_dict_value_tuple_elem_dict_value_callable_abis,
            target.set_elem_dict_value_tuple_elem_dict_value_callable_abis,
            preserve_existing,
        )
    )


def _copy_dict_tuple_ref_metadata(
    target: MirVar,
    source: MirVar,
    *,
    preserve_existing: bool,
) -> None:
    """Copy fixed callable metadata for dict, tuple, and ref storage."""

    target.dict_value_callable_abi = _selected_metadata_value(
        source.dict_value_callable_abi,
        target.dict_value_callable_abi,
        preserve_existing,
    )
    target.dict_value_list_elem_callable_abi = _selected_metadata_value(
        source.dict_value_list_elem_callable_abi,
        target.dict_value_list_elem_callable_abi,
        preserve_existing,
    )
    target.dict_value_tuple_elem_callable_abis = _selected_metadata_value(
        source.dict_value_tuple_elem_callable_abis,
        target.dict_value_tuple_elem_callable_abis,
        preserve_existing,
    )
    target.dict_value_tuple_elem_tuple_elem_callable_abis = _selected_metadata_value(
        source.dict_value_tuple_elem_tuple_elem_callable_abis,
        target.dict_value_tuple_elem_tuple_elem_callable_abis,
        preserve_existing,
    )
    target.dict_value_tuple_elem_list_elem_callable_abis = _selected_metadata_value(
        source.dict_value_tuple_elem_list_elem_callable_abis,
        target.dict_value_tuple_elem_list_elem_callable_abis,
        preserve_existing,
    )
    target.dict_value_tuple_elem_dict_value_callable_abis = _selected_metadata_value(
        source.dict_value_tuple_elem_dict_value_callable_abis,
        target.dict_value_tuple_elem_dict_value_callable_abis,
        preserve_existing,
    )
    target.tuple_elem_callable_abis = _selected_metadata_value(
        source.tuple_elem_callable_abis,
        target.tuple_elem_callable_abis,
        preserve_existing,
    )
    target.tuple_elem_tuple_elem_callable_abis = _selected_metadata_value(
        source.tuple_elem_tuple_elem_callable_abis,
        target.tuple_elem_tuple_elem_callable_abis,
        preserve_existing,
    )
    target.tuple_elem_list_elem_callable_abis = _selected_metadata_value(
        source.tuple_elem_list_elem_callable_abis,
        target.tuple_elem_list_elem_callable_abis,
        preserve_existing,
    )
    target.tuple_elem_dict_value_callable_abis = _selected_metadata_value(
        source.tuple_elem_dict_value_callable_abis,
        target.tuple_elem_dict_value_callable_abis,
        preserve_existing,
    )
    target.tuple_elem_ref_inner_callable_abis = _selected_metadata_value(
        source.tuple_elem_ref_inner_callable_abis,
        target.tuple_elem_ref_inner_callable_abis,
        preserve_existing,
    )
    target.ref_inner_callable_abi = _selected_metadata_value(
        source.ref_inner_callable_abi, target.ref_inner_callable_abi, preserve_existing
    )
    target.ref_inner_callable_storage_abi = _selected_metadata_value(
        source.ref_inner_callable_storage_abi,
        target.ref_inner_callable_storage_abi,
        preserve_existing,
    )
    target.ref_inner_tuple_elem_callable_abis = _selected_metadata_value(
        source.ref_inner_tuple_elem_callable_abis,
        target.ref_inner_tuple_elem_callable_abis,
        preserve_existing,
    )
    target.ref_inner_tuple_elem_list_elem_callable_abis = _selected_metadata_value(
        source.ref_inner_tuple_elem_list_elem_callable_abis,
        target.ref_inner_tuple_elem_list_elem_callable_abis,
        preserve_existing,
    )
    target.ref_inner_tuple_elem_tuple_elem_callable_abis = _selected_metadata_value(
        source.ref_inner_tuple_elem_tuple_elem_callable_abis,
        target.ref_inner_tuple_elem_tuple_elem_callable_abis,
        preserve_existing,
    )
    target.ref_inner_tuple_elem_dict_value_callable_abis = _selected_metadata_value(
        source.ref_inner_tuple_elem_dict_value_callable_abis,
        target.ref_inner_tuple_elem_dict_value_callable_abis,
        preserve_existing,
    )


def _selected_metadata_value[ValueT](
    source: ValueT,
    current: ValueT,
    preserve_existing: bool,
) -> ValueT:
    """Ignore ``None`` in preserving copy while keeping original copy semantics otherwise."""

    if preserve_existing and source is None:
        return current
    return source
