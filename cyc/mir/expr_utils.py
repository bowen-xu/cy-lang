"""Shared MIR lowering helpers for expressions and lvalues."""

from __future__ import annotations

from dataclasses import field
from typing import Any

from cyc.hir.nodes import (
    HirArrayType,
    HirAttr,
    HirCall,
    HirClass,
    HirCrefType,
    HirDictType,
    HirExpression,
    HirFuncType,
    HirFunction,
    HirListType,
    HirNameRef,
    HirRefType,
    HirSetType,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    HirVrefType,
)
from cyc.mir.callable_storage_abi import clean_callable_storage_abi_for_type, project_callable_storage_fields_for_abi
from cyc.mir.exception_abi import exception_record_field_index, is_exception_record_type
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode


_CALLABLE_STORAGE_METADATA_FIELDS = (
    "callable_storage_abi",
    "callable_abi",
    "legacy_callable_boundary",
    "list_elem_callable_abi",
    "list_elem_list_elem_callable_abi",
    "list_elem_tuple_elem_callable_abis",
    "list_elem_tuple_elem_tuple_elem_callable_abis",
    "list_elem_tuple_elem_list_elem_callable_abis",
    "list_elem_tuple_elem_dict_value_callable_abis",
    "list_elem_dict_value_callable_abi",
    "list_elem_dict_value_list_elem_callable_abi",
    "list_elem_dict_value_tuple_elem_callable_abis",
    "list_elem_dict_value_tuple_elem_list_elem_callable_abis",
    "list_elem_dict_value_tuple_elem_tuple_elem_callable_abis",
    "list_elem_dict_value_tuple_elem_dict_value_callable_abis",
    "set_elem_callable_abi",
    "set_elem_list_elem_callable_abi",
    "set_elem_tuple_elem_callable_abis",
    "set_elem_tuple_elem_tuple_elem_callable_abis",
    "set_elem_tuple_elem_list_elem_callable_abis",
    "set_elem_tuple_elem_dict_value_callable_abis",
    "set_elem_dict_value_callable_abi",
    "set_elem_dict_value_list_elem_callable_abi",
    "set_elem_dict_value_tuple_elem_callable_abis",
    "set_elem_dict_value_tuple_elem_list_elem_callable_abis",
    "set_elem_dict_value_tuple_elem_tuple_elem_callable_abis",
    "set_elem_dict_value_tuple_elem_dict_value_callable_abis",
    "dict_value_callable_abi",
    "dict_value_list_elem_callable_abi",
    "dict_value_tuple_elem_callable_abis",
    "dict_value_tuple_elem_tuple_elem_callable_abis",
    "dict_value_tuple_elem_list_elem_callable_abis",
    "dict_value_tuple_elem_dict_value_callable_abis",
    "tuple_elem_callable_abis",
    "tuple_elem_tuple_elem_callable_abis",
    "tuple_elem_list_elem_callable_abis",
    "tuple_elem_dict_value_callable_abis",
    "tuple_elem_ref_inner_callable_abis",
    "ref_inner_callable_abi",
    "ref_inner_callable_storage_abi",
    "ref_inner_tuple_elem_callable_abis",
    "ref_inner_tuple_elem_list_elem_callable_abis",
    "ref_inner_tuple_elem_tuple_elem_callable_abis",
    "ref_inner_tuple_elem_dict_value_callable_abis",
)


class ExpressionHelperMixin:
    """Provide expression utility helpers used across MIR lowering mixins."""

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
            result._callable_env_owned = True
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
                result._tuple_env_owned = True
            return
        if isinstance(result_type, HirArrayType):
            if returns_clean_array:
                self._mark_clean_callable_storage_abi(result, result_type)
            return
        if self._tuple_needs_cleanup(result_type):
            result._tuple_env_owned = True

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

    def _has_registered_cleanup_owner(self, var_name: str) -> bool:
        return any(name == var_name for _kind, name, _metadata in getattr(self, "_cleanup_vars", []))

    def _callable_storage_child_abi(self, abi, expected_kind: str):
        if abi is None or not hasattr(abi, "child"):
            return None
        return abi.child(expected_kind)

    def _callable_storage_children_for(self, abi, expected_kind: str):
        if abi is None or not hasattr(abi, "children_for"):
            return ()
        return abi.children_for(expected_kind)

    def _callable_storage_has_child_coverage(self, abi, expected_kind: str, count: int) -> bool:
        return len(self._callable_storage_children_for(abi, expected_kind)) >= count

    def _list_element_callable_storage_abi(self, list_var: MirVar | None, list_callable_storage_abi=None):
        if list_callable_storage_abi is None and list_var is not None:
            list_callable_storage_abi = getattr(list_var, "callable_storage_abi", None)
        return self._callable_storage_child_abi(list_callable_storage_abi, "list")

    def _dict_value_callable_storage_abi(self, dict_var: MirVar | None, dict_callable_storage_abi=None):
        if dict_callable_storage_abi is None and dict_var is not None:
            dict_callable_storage_abi = getattr(dict_var, "callable_storage_abi", None)
        return self._callable_storage_child_abi(dict_callable_storage_abi, "dict_value")

    def _set_element_callable_storage_abi(self, set_var: MirVar | None, set_callable_storage_abi=None):
        if set_callable_storage_abi is None and set_var is not None:
            set_callable_storage_abi = getattr(set_var, "callable_storage_abi", None)
        return self._callable_storage_child_abi(set_callable_storage_abi, "set")

    def _ref_inner_callable_storage_abi(self, ref_var: MirVar | None, ref_callable_storage_abi=None):
        if ref_callable_storage_abi is None and ref_var is not None:
            ref_callable_storage_abi = getattr(ref_var, "callable_storage_abi", None)
        return self._callable_storage_child_abi(ref_callable_storage_abi, "ref")

    def _callable_storage_legacy_field(
        self,
        projected_fields: dict[str, object],
        key: str,
        source: MirVar | None = None,
        source_key: str | None = None,
    ):
        value = projected_fields.get(key)
        if value is not None:
            return value
        if source is None:
            return None
        return getattr(source, source_key or key, None)

    def _merge_callable_storage_metadata(
        self,
        projected_fields: dict[str, object],
        fallback_fields: dict[str, object],
    ) -> dict[str, object]:
        return {
            key: projected_fields.get(key) if projected_fields.get(key) is not None else value
            for key, value in fallback_fields.items()
        }

    def _project_list_element_callable_metadata(self, list_var: MirVar | None, list_callable_storage_abi=None) -> dict[str, object]:
        if list_callable_storage_abi is None and list_var is not None:
            list_callable_storage_abi = getattr(list_var, "callable_storage_abi", None)
        projected = project_callable_storage_fields_for_abi(list_callable_storage_abi)
        elem_storage_abi = self._list_element_callable_storage_abi(list_var, list_callable_storage_abi)
        field_map = (
            ("elem_callable_abi", "list_elem_callable_abi"),
            ("elem_list_elem_callable_abi", "list_elem_list_elem_callable_abi"),
            ("elem_tuple_elem_callable_abis", "list_elem_tuple_elem_callable_abis"),
            ("elem_tuple_elem_list_elem_callable_abis", "list_elem_tuple_elem_list_elem_callable_abis"),
            ("elem_tuple_elem_tuple_elem_callable_abis", "list_elem_tuple_elem_tuple_elem_callable_abis"),
            ("elem_tuple_elem_dict_value_callable_abis", "list_elem_tuple_elem_dict_value_callable_abis"),
            ("elem_dict_value_callable_abi", "list_elem_dict_value_callable_abi"),
            ("elem_dict_value_list_elem_callable_abi", "list_elem_dict_value_list_elem_callable_abi"),
            ("elem_dict_value_tuple_elem_callable_abis", "list_elem_dict_value_tuple_elem_callable_abis"),
            ("elem_dict_value_tuple_elem_list_elem_callable_abis", "list_elem_dict_value_tuple_elem_list_elem_callable_abis"),
            ("elem_dict_value_tuple_elem_tuple_elem_callable_abis", "list_elem_dict_value_tuple_elem_tuple_elem_callable_abis"),
            ("elem_dict_value_tuple_elem_dict_value_callable_abis", "list_elem_dict_value_tuple_elem_dict_value_callable_abis"),
        )
        metadata = {
            key: self._callable_storage_legacy_field(projected, key, list_var, source_key)
            for key, source_key in field_map
        }
        metadata["callable_storage_abi"] = elem_storage_abi
        metadata["elem_ref_inner_callable_abi"] = self._ref_inner_callable_abi_for_storage_abi(elem_storage_abi)
        return metadata

    def _project_dict_value_callable_metadata(self, dict_var: MirVar | None, dict_callable_storage_abi=None) -> dict[str, object]:
        if dict_callable_storage_abi is None and dict_var is not None:
            dict_callable_storage_abi = getattr(dict_var, "callable_storage_abi", None)
        projected = project_callable_storage_fields_for_abi(dict_callable_storage_abi)
        value_storage_abi = self._dict_value_callable_storage_abi(dict_var, dict_callable_storage_abi)
        field_map = (
            ("value_callable_abi", "dict_value_callable_abi"),
            ("value_list_elem_callable_abi", "dict_value_list_elem_callable_abi"),
            ("value_tuple_elem_callable_abis", "dict_value_tuple_elem_callable_abis"),
            ("value_tuple_elem_list_elem_callable_abis", "dict_value_tuple_elem_list_elem_callable_abis"),
            ("value_tuple_elem_tuple_elem_callable_abis", "dict_value_tuple_elem_tuple_elem_callable_abis"),
            ("value_tuple_elem_dict_value_callable_abis", "dict_value_tuple_elem_dict_value_callable_abis"),
        )
        metadata = {
            key: self._callable_storage_legacy_field(projected, key, dict_var, source_key)
            for key, source_key in field_map
        }
        metadata["callable_storage_abi"] = value_storage_abi
        metadata["value_ref_inner_callable_abi"] = self._ref_inner_callable_abi_for_storage_abi(value_storage_abi)
        return metadata

    def _ref_inner_callable_abi_for_storage_abi(self, abi) -> str | None:
        child = self._ref_inner_callable_storage_abi(None, abi)
        if (
            child is not None
            and getattr(child, "kind", None) == "callable"
        ):
            return "clean"
        return None

    def _project_set_element_callable_metadata(self, set_var: MirVar | None, set_callable_storage_abi=None) -> dict[str, object]:
        if set_callable_storage_abi is None and set_var is not None:
            set_callable_storage_abi = getattr(set_var, "callable_storage_abi", None)
        projected = project_callable_storage_fields_for_abi(set_callable_storage_abi)
        field_map = (
            ("elem_callable_abi", "set_elem_callable_abi"),
            ("elem_list_elem_callable_abi", "set_elem_list_elem_callable_abi"),
            ("elem_tuple_elem_callable_abis", "set_elem_tuple_elem_callable_abis"),
            ("elem_tuple_elem_list_elem_callable_abis", "set_elem_tuple_elem_list_elem_callable_abis"),
            ("elem_tuple_elem_tuple_elem_callable_abis", "set_elem_tuple_elem_tuple_elem_callable_abis"),
            ("elem_tuple_elem_dict_value_callable_abis", "set_elem_tuple_elem_dict_value_callable_abis"),
            ("elem_dict_value_callable_abi", "set_elem_dict_value_callable_abi"),
            ("elem_dict_value_list_elem_callable_abi", "set_elem_dict_value_list_elem_callable_abi"),
            ("elem_dict_value_tuple_elem_callable_abis", "set_elem_dict_value_tuple_elem_callable_abis"),
            ("elem_dict_value_tuple_elem_list_elem_callable_abis", "set_elem_dict_value_tuple_elem_list_elem_callable_abis"),
            ("elem_dict_value_tuple_elem_tuple_elem_callable_abis", "set_elem_dict_value_tuple_elem_tuple_elem_callable_abis"),
            ("elem_dict_value_tuple_elem_dict_value_callable_abis", "set_elem_dict_value_tuple_elem_dict_value_callable_abis"),
        )
        metadata = {
            key: self._callable_storage_legacy_field(projected, key, set_var, source_key)
            for key, source_key in field_map
        }
        elem_storage_abi = self._set_element_callable_storage_abi(set_var, set_callable_storage_abi)
        metadata["callable_storage_abi"] = elem_storage_abi
        metadata["elem_ref_inner_callable_abi"] = self._ref_inner_callable_abi_for_storage_abi(elem_storage_abi)
        return metadata

    def _array_element_callable_storage_abi(self, array_var: MirVar | None, array_callable_storage_abi=None):
        if array_callable_storage_abi is None and array_var is not None:
            array_callable_storage_abi = (
                getattr(array_var, "ref_inner_callable_storage_abi", None)
                or getattr(array_var, "callable_storage_abi", None)
            )
        ref_inner_abi = self._ref_inner_callable_storage_abi(None, array_callable_storage_abi)
        if ref_inner_abi is not None:
            array_callable_storage_abi = ref_inner_abi
        return self._callable_storage_child_abi(array_callable_storage_abi, "array")

    def _apply_array_element_callable_storage_metadata(
        self,
        target: MirVar,
        target_type: HirType | None,
        array_var: MirVar | None,
        array_callable_storage_abi=None,
    ):
        elem_storage_abi = self._array_element_callable_storage_abi(array_var, array_callable_storage_abi)
        target.callable_storage_abi = elem_storage_abi
        self._apply_projected_callable_storage_metadata(
            target,
            target_type,
            project_callable_storage_fields_for_abi(elem_storage_abi),
        )
        return elem_storage_abi

    def _container_free_callable_metadata(self, container_var: MirVar, kind: str) -> dict[str, object]:
        callable_storage_abi = getattr(container_var, "callable_storage_abi", None)
        if kind == "list":
            metadata = self._project_list_element_callable_metadata(container_var, callable_storage_abi)
        elif kind == "dict":
            metadata = self._project_dict_value_callable_metadata(container_var, callable_storage_abi)
        elif kind == "set":
            metadata = self._project_set_element_callable_metadata(container_var, callable_storage_abi)
        else:
            metadata = {}
        return {
            **metadata,
            "callable_storage_abi": callable_storage_abi,
        }

    def _tuple_child_callable_storage_abi(
        self,
        tuple_callable_storage_abi,
        index: int,
    ):
        if tuple_callable_storage_abi is None:
            return None
        return tuple_callable_storage_abi.child_at("tuple", index)

    def _tuple_child_callable_storage_abis(self, tuple_callable_storage_abi):
        return self._callable_storage_children_for(tuple_callable_storage_abi, "tuple")

    def _variant_member_callable_storage_abi(
        self,
        variant_callable_storage_abi,
        index: int,
    ):
        if variant_callable_storage_abi is None:
            return None
        return variant_callable_storage_abi.child_at("variant", index)

    def _variant_member_callable_storage_abis(self, variant_callable_storage_abi):
        return self._callable_storage_children_for(variant_callable_storage_abi, "variant")

    def _project_tuple_element_callable_metadata(
        self,
        tuple_var: MirVar | None,
        index: int,
        tuple_callable_storage_abi=None,
    ) -> dict[str, object]:
        if tuple_callable_storage_abi is None and tuple_var is not None:
            tuple_callable_storage_abi = getattr(tuple_var, "callable_storage_abi", None)
        child_abi = self._tuple_child_callable_storage_abi(tuple_callable_storage_abi, index)
        projected = project_callable_storage_fields_for_abi(child_abi)

        def indexed(source_key: str):
            values = getattr(tuple_var, source_key, None) if tuple_var is not None else None
            if values is not None and index < len(values):
                return values[index]
            return None

        field_map = (
            ("callable_abi", "tuple_elem_callable_abis"),
            ("elem_list_elem_callable_abi", "tuple_elem_list_elem_callable_abis"),
            ("elem_tuple_elem_callable_abis", "tuple_elem_tuple_elem_callable_abis"),
            ("value_callable_abi", "tuple_elem_dict_value_callable_abis"),
            ("ref_inner_callable_abi", "tuple_elem_ref_inner_callable_abis"),
        )
        metadata = {
            key: projected.get(key) if projected.get(key) is not None else indexed(source_key)
            for key, source_key in field_map
        }
        metadata["callable_storage_abi"] = child_abi
        metadata.update({
            key: projected.get(key)
            for key in (
                "elem_callable_abi",
                "elem_tuple_elem_list_elem_callable_abis",
                "elem_tuple_elem_tuple_elem_callable_abis",
                "elem_tuple_elem_dict_value_callable_abis",
                "elem_dict_value_callable_abi",
                "elem_dict_value_list_elem_callable_abi",
                "elem_dict_value_tuple_elem_callable_abis",
                "elem_dict_value_tuple_elem_list_elem_callable_abis",
                "elem_dict_value_tuple_elem_tuple_elem_callable_abis",
                "elem_dict_value_tuple_elem_dict_value_callable_abis",
                "value_list_elem_callable_abi",
                "value_tuple_elem_callable_abis",
                "value_tuple_elem_list_elem_callable_abis",
                "value_tuple_elem_tuple_elem_callable_abis",
                "value_tuple_elem_dict_value_callable_abis",
                "tuple_elem_callable_abis",
                "tuple_elem_list_elem_callable_abis",
                "tuple_elem_tuple_elem_callable_abis",
                "tuple_elem_dict_value_callable_abis",
            )
        })
        if (
            child_abi is not None
            and getattr(child_abi, "kind", None) == "list"
            and metadata.get("elem_callable_abi") is not None
        ):
            if metadata.get("elem_list_elem_callable_abi") is None:
                metadata["elem_list_elem_callable_abi"] = metadata["elem_callable_abi"]
            metadata["elem_callable_abi"] = None
        return metadata

    def _apply_projected_callable_storage_metadata(
        self,
        target: MirVar,
        target_type: HirType | None,
        metadata: dict[str, object],
    ) -> None:
        target_type = self._canonical_type(target_type)
        if (
            metadata.get("callable_storage_abi") is not None
            and getattr(target, "callable_storage_abi", None) is None
        ):
            target.callable_storage_abi = metadata.get("callable_storage_abi")
        if metadata.get("callable_abi") is not None:
            target.callable_abi = metadata.get("callable_abi")
        ref_inner_callable_abi = (
            metadata.get("ref_inner_callable_abi")
            or metadata.get("elem_ref_inner_callable_abi")
            or metadata.get("value_ref_inner_callable_abi")
        )
        if (
            isinstance(target_type, (HirRefType, HirCrefType))
            and isinstance(self._canonical_type(target_type.inner), HirFuncType)
            and ref_inner_callable_abi is not None
        ):
            target.ref_inner_callable_abi = ref_inner_callable_abi
        if (
            isinstance(target_type, (HirRefType, HirCrefType))
            and isinstance(self._canonical_type(target_type.inner), HirTupleType)
        ):
            if metadata.get("ref_inner_tuple_elem_callable_abis") is not None:
                target.ref_inner_tuple_elem_callable_abis = metadata.get("ref_inner_tuple_elem_callable_abis")
            if metadata.get("ref_inner_tuple_elem_list_elem_callable_abis") is not None:
                target.ref_inner_tuple_elem_list_elem_callable_abis = metadata.get(
                    "ref_inner_tuple_elem_list_elem_callable_abis"
                )
            if metadata.get("ref_inner_tuple_elem_tuple_elem_callable_abis") is not None:
                target.ref_inner_tuple_elem_tuple_elem_callable_abis = metadata.get(
                    "ref_inner_tuple_elem_tuple_elem_callable_abis"
                )
            if metadata.get("ref_inner_tuple_elem_dict_value_callable_abis") is not None:
                target.ref_inner_tuple_elem_dict_value_callable_abis = metadata.get(
                    "ref_inner_tuple_elem_dict_value_callable_abis"
                )
        target_storage_abi = getattr(target, "callable_storage_abi", None)
        if (
            isinstance(target_type, (HirRefType, HirCrefType))
            and target_storage_abi is not None
            and getattr(target_storage_abi, "kind", None) == "ref"
        ):
            inner_storage_abi = self._ref_inner_callable_storage_abi(None, target_storage_abi)
            if inner_storage_abi is not None:
                target.ref_inner_callable_storage_abi = inner_storage_abi
        elem_callable_abi = metadata.get("elem_callable_abi")
        if isinstance(target_type, HirSetType):
            elem_callable_abi = None
        elem_list_elem_callable_abi = metadata.get("elem_list_elem_callable_abi")
        if (
            isinstance(target_type, HirListType)
            and isinstance(self._canonical_type(target_type.inner), HirFuncType)
            and elem_callable_abi is not None
            and elem_list_elem_callable_abi is None
        ):
            elem_list_elem_callable_abi = elem_callable_abi
            elem_callable_abi = None
        elem_keys = (
            "elem_callable_abi",
            "elem_list_elem_callable_abi",
            "elem_tuple_elem_callable_abis",
            "elem_tuple_elem_list_elem_callable_abis",
            "elem_tuple_elem_tuple_elem_callable_abis",
            "elem_tuple_elem_dict_value_callable_abis",
            "elem_dict_value_callable_abi",
            "elem_dict_value_list_elem_callable_abi",
            "elem_dict_value_tuple_elem_callable_abis",
            "elem_dict_value_tuple_elem_list_elem_callable_abis",
            "elem_dict_value_tuple_elem_tuple_elem_callable_abis",
            "elem_dict_value_tuple_elem_dict_value_callable_abis",
            "elem_ref_inner_callable_abi",
        )
        if any(metadata.get(key) is not None for key in elem_keys):
            self._apply_list_element_callable_metadata(
                target,
                target_type,
                elem_callable_abi=elem_callable_abi,
                elem_list_elem_callable_abi=elem_list_elem_callable_abi,
                elem_tuple_elem_callable_abis=metadata.get("elem_tuple_elem_callable_abis"),
                elem_tuple_elem_list_elem_callable_abis=metadata.get("elem_tuple_elem_list_elem_callable_abis"),
                elem_tuple_elem_tuple_elem_callable_abis=metadata.get("elem_tuple_elem_tuple_elem_callable_abis"),
                elem_tuple_elem_dict_value_callable_abis=metadata.get("elem_tuple_elem_dict_value_callable_abis"),
                elem_dict_value_callable_abi=metadata.get("elem_dict_value_callable_abi"),
                elem_dict_value_list_elem_callable_abi=metadata.get("elem_dict_value_list_elem_callable_abi"),
                elem_dict_value_tuple_elem_callable_abis=metadata.get("elem_dict_value_tuple_elem_callable_abis"),
                elem_dict_value_tuple_elem_list_elem_callable_abis=metadata.get("elem_dict_value_tuple_elem_list_elem_callable_abis"),
                elem_dict_value_tuple_elem_tuple_elem_callable_abis=metadata.get("elem_dict_value_tuple_elem_tuple_elem_callable_abis"),
                elem_dict_value_tuple_elem_dict_value_callable_abis=metadata.get("elem_dict_value_tuple_elem_dict_value_callable_abis"),
                elem_ref_inner_callable_abi=metadata.get("elem_ref_inner_callable_abi"),
            )
        value_keys = (
            "value_callable_abi",
            "value_list_elem_callable_abi",
            "value_tuple_elem_callable_abis",
            "value_tuple_elem_list_elem_callable_abis",
            "value_tuple_elem_tuple_elem_callable_abis",
            "value_tuple_elem_dict_value_callable_abis",
            "value_ref_inner_callable_abi",
        )
        if any(metadata.get(key) is not None for key in value_keys):
            self._apply_dict_value_callable_metadata(
                target,
                target_type,
                value_callable_abi=metadata.get("value_callable_abi"),
                value_list_elem_callable_abi=metadata.get("value_list_elem_callable_abi"),
                value_tuple_elem_callable_abis=metadata.get("value_tuple_elem_callable_abis"),
                value_tuple_elem_list_elem_callable_abis=metadata.get("value_tuple_elem_list_elem_callable_abis"),
                value_tuple_elem_tuple_elem_callable_abis=metadata.get("value_tuple_elem_tuple_elem_callable_abis"),
                value_tuple_elem_dict_value_callable_abis=metadata.get("value_tuple_elem_dict_value_callable_abis"),
                value_ref_inner_callable_abi=metadata.get("value_ref_inner_callable_abi"),
            )
        if isinstance(target_type, HirSetType) and metadata.get("elem_callable_abi") is not None:
            target.set_elem_callable_abi = metadata.get("elem_callable_abi")
        if isinstance(target_type, HirTupleType):
            if metadata.get("tuple_elem_callable_abis") is not None:
                target.tuple_elem_callable_abis = metadata.get("tuple_elem_callable_abis")
            if metadata.get("tuple_elem_list_elem_callable_abis") is not None:
                target.tuple_elem_list_elem_callable_abis = metadata.get("tuple_elem_list_elem_callable_abis")
            if metadata.get("tuple_elem_tuple_elem_callable_abis") is not None:
                target.tuple_elem_tuple_elem_callable_abis = metadata.get("tuple_elem_tuple_elem_callable_abis")
            if metadata.get("tuple_elem_dict_value_callable_abis") is not None:
                target.tuple_elem_dict_value_callable_abis = metadata.get("tuple_elem_dict_value_callable_abis")
            if metadata.get("tuple_elem_ref_inner_callable_abis") is not None:
                target.tuple_elem_ref_inner_callable_abis = metadata.get("tuple_elem_ref_inner_callable_abis")

    def _apply_class_field_callable_storage_metadata(
        self,
        target: MirVar,
        class_name: str | None,
        field_name: str,
        field_type: HirType | None,
    ) -> None:
        field_storage_abi = self._class_field_clean_callable_storage_abi(class_name, field_name, field_type)
        metadata: dict[str, object] = dict(project_callable_storage_fields_for_abi(field_storage_abi))
        if self._class_field_uses_clean_callable_storage(class_name, field_name, field_type):
            metadata.setdefault("callable_abi", "clean")
        tuple_abis = self._class_field_clean_callable_tuple_abis(class_name, field_name, field_type)
        if tuple_abis is not None:
            metadata.setdefault("tuple_elem_callable_abis", tuple_abis)
        list_elem_callable_abi = self._class_field_clean_callable_list_elem_abi(class_name, field_name, field_type)
        if list_elem_callable_abi is not None:
            metadata.setdefault("elem_callable_abi", list_elem_callable_abi)
        list_list_elem_callable_abi = self._class_field_clean_callable_list_list_elem_abi(
            class_name,
            field_name,
            field_type,
        )
        if list_list_elem_callable_abi is not None:
            metadata.setdefault("elem_list_elem_callable_abi", list_list_elem_callable_abi)
        list_tuple_abis = self._class_field_clean_callable_list_tuple_abis(class_name, field_name, field_type)
        if list_tuple_abis is not None:
            metadata.setdefault("elem_tuple_elem_callable_abis", list_tuple_abis)
        list_tuple_list_abis = self._list_elem_tuple_list_elem_callable_abis_for_clean_signature(field_type)
        if list_tuple_list_abis is not None:
            metadata.setdefault("elem_tuple_elem_list_elem_callable_abis", list_tuple_list_abis)
        list_tuple_tuple_abis = self._list_elem_tuple_tuple_elem_callable_abis_for_clean_signature(field_type)
        if list_tuple_tuple_abis is not None:
            metadata.setdefault("elem_tuple_elem_tuple_elem_callable_abis", list_tuple_tuple_abis)
        list_tuple_dict_abis = self._list_elem_tuple_dict_value_callable_abis_for_clean_signature(field_type)
        if list_tuple_dict_abis is not None:
            metadata.setdefault("elem_tuple_elem_dict_value_callable_abis", list_tuple_dict_abis)
        dict_value_callable_abi = self._class_field_clean_callable_dict_value_abi(class_name, field_name, field_type)
        if dict_value_callable_abi is not None:
            metadata.setdefault("value_callable_abi", dict_value_callable_abi)
        dict_value_list_elem_callable_abi = self._class_field_clean_callable_dict_list_elem_abi(
            class_name,
            field_name,
            field_type,
        )
        if dict_value_list_elem_callable_abi is not None:
            metadata.setdefault("value_list_elem_callable_abi", dict_value_list_elem_callable_abi)
        dict_tuple_abis = self._class_field_clean_callable_dict_tuple_abis(class_name, field_name, field_type)
        if dict_tuple_abis is not None:
            metadata.setdefault("value_tuple_elem_callable_abis", dict_tuple_abis)
        dict_tuple_list_abis = self._dict_value_tuple_list_elem_callable_abis_for_clean_signature(field_type)
        if dict_tuple_list_abis is not None:
            metadata.setdefault("value_tuple_elem_list_elem_callable_abis", dict_tuple_list_abis)
        dict_tuple_tuple_abis = self._dict_value_tuple_tuple_elem_callable_abis_for_clean_signature(field_type)
        if dict_tuple_tuple_abis is not None:
            metadata.setdefault("value_tuple_elem_tuple_elem_callable_abis", dict_tuple_tuple_abis)
        dict_tuple_dict_abis = self._dict_value_tuple_dict_value_callable_abis_for_clean_signature(field_type)
        if dict_tuple_dict_abis is not None:
            metadata.setdefault("value_tuple_elem_dict_value_callable_abis", dict_tuple_dict_abis)
        target_storage_abi = field_storage_abi or self._callable_storage_abi_for_clean_signature(field_type)
        if not metadata and target_storage_abi is None:
            return
        if target_storage_abi is not None:
            metadata.setdefault("callable_storage_abi", target_storage_abi)
        if metadata:
            self._apply_projected_callable_storage_metadata(target, field_type, metadata)

    def _expr_storage_type_hint(self, expr: HirExpression):
        typ = getattr(expr, "resolved_type", None)
        if typ is not None:
            return typ
        if isinstance(expr, HirNameRef):
            resolved = getattr(expr, "resolved_def", None)
            typ = getattr(resolved, "resolved_type", None) or getattr(resolved, "type_annotation", None)
            if typ is not None:
                expr.resolved_type = typ
                return typ
        return None

    def _tuple_literal_callable_abis(
        self,
        expr: HirTupleLiteral,
        tuple_type: HirTupleType,
    ) -> tuple[str | None, ...] | None:
        abis: list[str | None] = []
        for index, elem_type in enumerate(tuple_type.elements):
            elem_type = self._canonical_type(elem_type)
            element = expr.elements[index] if index < len(expr.elements) else None
            if isinstance(elem_type, HirFuncType) and self._expr_lowers_to_clean_callable(element):
                abis.append("clean")
            else:
                abis.append(None)
        return tuple(abis) if any(abi == "clean" for abi in abis) else None

    def _tuple_type_callable_abis_for_clean_signature(
        self,
        tuple_type: HirType | None,
    ) -> tuple[str | None, ...] | None:
        tuple_type = self._canonical_type(tuple_type)
        if not isinstance(tuple_type, HirTupleType):
            return None
        abis: list[str | None] = []
        for elem_type in tuple_type.elements:
            elem_type = self._canonical_type(elem_type)
            abis.append("clean" if isinstance(elem_type, HirFuncType) else None)
        return tuple(abis) if any(abi == "clean" for abi in abis) else None

    def _tuple_type_list_elem_callable_abis_for_clean_signature(
        self,
        tuple_type: HirType | None,
    ) -> tuple[str | None, ...] | None:
        tuple_type = self._canonical_type(tuple_type)
        if not isinstance(tuple_type, HirTupleType):
            return None
        abis: list[str | None] = []
        for elem_type in tuple_type.elements:
            elem_type = self._canonical_type(elem_type)
            if isinstance(elem_type, HirListType) and isinstance(self._canonical_type(elem_type.inner), HirFuncType):
                abis.append("clean")
            else:
                abis.append(None)
        return tuple(abis) if any(abi == "clean" for abi in abis) else None

    def _tuple_type_dict_value_callable_abis_for_clean_signature(
        self,
        tuple_type: HirType | None,
    ) -> tuple[str | None, ...] | None:
        tuple_type = self._canonical_type(tuple_type)
        if not isinstance(tuple_type, HirTupleType):
            return None
        abis: list[str | None] = []
        for elem_type in tuple_type.elements:
            elem_type = self._canonical_type(elem_type)
            if (
                isinstance(elem_type, HirDictType)
                and (
                    self._dict_value_callable_abi_for_clean_signature(elem_type) == "clean"
                    or self._dict_value_list_elem_callable_abi_for_clean_signature(elem_type) is not None
                    or self._dict_value_tuple_callable_abis_for_clean_signature(elem_type) is not None
                    or self._dict_value_tuple_list_elem_callable_abis_for_clean_signature(elem_type) is not None
                    or self._dict_value_tuple_tuple_elem_callable_abis_for_clean_signature(elem_type) is not None
                    or self._dict_value_tuple_dict_value_callable_abis_for_clean_signature(elem_type) is not None
                )
            ):
                abis.append("clean")
            else:
                abis.append(None)
        return tuple(abis) if any(abi == "clean" for abi in abis) else None

    def _tuple_type_tuple_elem_callable_abis_for_clean_signature(
        self,
        tuple_type: HirType | None,
    ) -> tuple[tuple[str | None, ...] | None, ...] | None:
        tuple_type = self._canonical_type(tuple_type)
        if not isinstance(tuple_type, HirTupleType):
            return None
        abis: list[tuple[str | None, ...] | None] = []
        for elem_type in tuple_type.elements:
            elem_type = self._canonical_type(elem_type)
            if isinstance(elem_type, HirTupleType):
                abis.append(self._tuple_type_callable_abis_for_clean_signature(elem_type))
            else:
                abis.append(None)
        return tuple(abis) if any(abi is not None for abi in abis) else None

    def _dict_value_callable_abi_for_clean_signature(self, dict_type: HirType | None) -> str | None:
        dict_type = self._canonical_type(dict_type)
        if not isinstance(dict_type, HirDictType):
            return None
        value_type = self._canonical_type(dict_type.value)
        return "clean" if isinstance(value_type, HirFuncType) else None

    def _dict_value_list_elem_callable_abi_for_clean_signature(self, dict_type: HirType | None) -> str | None:
        dict_type = self._canonical_type(dict_type)
        if not isinstance(dict_type, HirDictType):
            return None
        value_type = self._canonical_type(dict_type.value)
        if isinstance(value_type, HirDictType):
            if self._dict_value_callable_abi_for_clean_signature(value_type) == "clean":
                return "clean"
            return self._dict_value_list_elem_callable_abi_for_clean_signature(value_type)
        if not isinstance(value_type, HirListType):
            return None
        value_inner = self._canonical_type(value_type.inner)
        if isinstance(value_inner, HirFuncType):
            return "clean"
        if isinstance(value_inner, HirListType):
            return self._list_elem_list_elem_callable_abi_for_clean_signature(value_type)
        if isinstance(value_inner, HirDictType):
            return self._list_elem_dict_value_callable_abi_for_clean_signature(value_type)
        return None

    def _list_elem_tuple_callable_abis_for_clean_signature(
        self,
        list_type: HirType | None,
    ) -> tuple[str | None, ...] | None:
        list_type = self._canonical_type(list_type)
        if not isinstance(list_type, HirListType):
            return None
        direct_tuple_abis = self._tuple_type_callable_abis_for_clean_signature(list_type.inner)
        if direct_tuple_abis is not None:
            return direct_tuple_abis
        inner_list = self._canonical_type(list_type.inner)
        if isinstance(inner_list, HirListType):
            return self._list_elem_tuple_callable_abis_for_clean_signature(inner_list)
        return None

    def _list_elem_tuple_list_elem_callable_abis_for_clean_signature(
        self,
        list_type: HirType | None,
    ) -> tuple[str | None, ...] | None:
        list_type = self._canonical_type(list_type)
        if not isinstance(list_type, HirListType):
            return None
        direct_tuple_abis = self._tuple_type_list_elem_callable_abis_for_clean_signature(list_type.inner)
        if direct_tuple_abis is not None:
            return direct_tuple_abis
        inner_list = self._canonical_type(list_type.inner)
        if isinstance(inner_list, HirListType):
            return self._list_elem_tuple_list_elem_callable_abis_for_clean_signature(inner_list)
        return None

    def _list_elem_tuple_tuple_elem_callable_abis_for_clean_signature(
        self,
        list_type: HirType | None,
    ) -> tuple[tuple[str | None, ...] | None, ...] | None:
        list_type = self._canonical_type(list_type)
        if not isinstance(list_type, HirListType):
            return None
        direct_tuple_abis = self._tuple_type_tuple_elem_callable_abis_for_clean_signature(list_type.inner)
        if direct_tuple_abis is not None:
            return direct_tuple_abis
        inner_list = self._canonical_type(list_type.inner)
        if isinstance(inner_list, HirListType):
            return self._list_elem_tuple_tuple_elem_callable_abis_for_clean_signature(inner_list)
        return None

    def _list_elem_tuple_dict_value_callable_abis_for_clean_signature(
        self,
        list_type: HirType | None,
    ) -> tuple[str | None, ...] | None:
        list_type = self._canonical_type(list_type)
        if not isinstance(list_type, HirListType):
            return None
        direct_tuple_abis = self._tuple_type_dict_value_callable_abis_for_clean_signature(list_type.inner)
        if direct_tuple_abis is not None:
            return direct_tuple_abis
        inner_list = self._canonical_type(list_type.inner)
        if isinstance(inner_list, HirListType):
            return self._list_elem_tuple_dict_value_callable_abis_for_clean_signature(inner_list)
        return None

    def _list_elem_list_elem_callable_abi_for_clean_signature(self, list_type: HirType | None) -> str | None:
        list_type = self._canonical_type(list_type)
        if not isinstance(list_type, HirListType):
            return None
        inner_list = self._canonical_type(list_type.inner)
        if not isinstance(inner_list, HirListType):
            return None
        inner_elem = self._canonical_type(inner_list.inner)
        if isinstance(inner_elem, HirFuncType):
            return "clean"
        if isinstance(inner_elem, HirListType):
            return self._list_elem_list_elem_callable_abi_for_clean_signature(inner_list)
        return None

    def _list_elem_dict_value_callable_abi_for_clean_signature(self, list_type: HirType | None) -> str | None:
        list_type = self._canonical_type(list_type)
        if not isinstance(list_type, HirListType):
            return None
        inner_dict = self._canonical_type(list_type.inner)
        if not isinstance(inner_dict, HirDictType):
            return None
        if self._dict_value_callable_abi_for_clean_signature(inner_dict) == "clean":
            return "clean"
        return self._dict_value_list_elem_callable_abi_for_clean_signature(inner_dict)

    def _list_elem_dict_tuple_callable_abis_for_clean_signature(
        self,
        list_type: HirType | None,
    ) -> tuple[str | None, ...] | None:
        list_type = self._canonical_type(list_type)
        if not isinstance(list_type, HirListType):
            return None
        inner_dict = self._canonical_type(list_type.inner)
        if not isinstance(inner_dict, HirDictType):
            return None
        return self._dict_value_tuple_callable_abis_for_clean_signature(inner_dict)

    def _list_elem_dict_tuple_tuple_elem_callable_abis_for_clean_signature(
        self,
        list_type: HirType | None,
    ) -> tuple[tuple[str | None, ...] | None, ...] | None:
        list_type = self._canonical_type(list_type)
        if not isinstance(list_type, HirListType):
            return None
        inner_dict = self._canonical_type(list_type.inner)
        if not isinstance(inner_dict, HirDictType):
            return None
        return self._dict_value_tuple_tuple_elem_callable_abis_for_clean_signature(inner_dict)

    def _list_elem_dict_tuple_list_elem_callable_abis_for_clean_signature(
        self,
        list_type: HirType | None,
    ) -> tuple[str | None, ...] | None:
        list_type = self._canonical_type(list_type)
        if not isinstance(list_type, HirListType):
            return None
        inner_dict = self._canonical_type(list_type.inner)
        if not isinstance(inner_dict, HirDictType):
            return None
        return self._dict_value_tuple_list_elem_callable_abis_for_clean_signature(inner_dict)

    def _list_elem_dict_tuple_dict_value_callable_abis_for_clean_signature(
        self,
        list_type: HirType | None,
    ) -> tuple[str | None, ...] | None:
        list_type = self._canonical_type(list_type)
        if not isinstance(list_type, HirListType):
            return None
        inner_dict = self._canonical_type(list_type.inner)
        if not isinstance(inner_dict, HirDictType):
            return None
        return self._dict_value_tuple_dict_value_callable_abis_for_clean_signature(inner_dict)

    def _apply_list_element_callable_metadata(
        self,
        target: MirVar,
        elem_type: HirType | None,
        *,
        elem_callable_abi: str | None = None,
        elem_list_elem_callable_abi: str | None = None,
        elem_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        elem_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_callable_abi: str | None = None,
        elem_dict_value_list_elem_callable_abi: str | None = None,
        elem_dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        elem_dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        elem_ref_inner_callable_abi: str | None = None,
        callable_storage_abi=None,
    ) -> None:
        elem_type = self._canonical_type(elem_type)
        if callable_storage_abi is not None:
            target.callable_storage_abi = callable_storage_abi
        if elem_callable_abi is not None:
            target.callable_abi = elem_callable_abi
        target_storage_abi = getattr(target, "callable_storage_abi", None)
        if (
            isinstance(elem_type, (HirRefType, HirCrefType))
            and target_storage_abi is not None
            and getattr(target_storage_abi, "kind", None) == "ref"
        ):
            inner_storage_abi = self._ref_inner_callable_storage_abi(None, target_storage_abi)
            if inner_storage_abi is not None:
                target.ref_inner_callable_storage_abi = inner_storage_abi
        if (
            isinstance(elem_type, (HirRefType, HirCrefType))
            and isinstance(self._canonical_type(elem_type.inner), HirFuncType)
            and elem_ref_inner_callable_abi is not None
        ):
            target.ref_inner_callable_abi = elem_ref_inner_callable_abi
        if isinstance(elem_type, HirListType):
            inner = self._canonical_type(elem_type.inner)
            if isinstance(inner, HirFuncType):
                target.list_elem_callable_abi = elem_list_elem_callable_abi
            elif isinstance(inner, HirListType):
                target.list_elem_list_elem_callable_abi = elem_list_elem_callable_abi
            elif isinstance(inner, HirDictType):
                target.list_elem_dict_value_callable_abi = (
                    elem_dict_value_callable_abi
                    or self._dict_value_callable_abi_for_clean_signature(inner)
                )
                target.list_elem_dict_value_list_elem_callable_abi = (
                    elem_dict_value_list_elem_callable_abi
                    or self._dict_value_list_elem_callable_abi_for_clean_signature(inner)
                )
                target.list_elem_dict_value_tuple_elem_callable_abis = (
                    elem_dict_value_tuple_elem_callable_abis
                    or self._dict_value_tuple_callable_abis_for_clean_signature(inner)
                )
                target.list_elem_dict_value_tuple_elem_list_elem_callable_abis = (
                    elem_dict_value_tuple_elem_list_elem_callable_abis
                    or self._dict_value_tuple_list_elem_callable_abis_for_clean_signature(inner)
                )
                target.list_elem_dict_value_tuple_elem_tuple_elem_callable_abis = (
                    elem_dict_value_tuple_elem_tuple_elem_callable_abis
                    or self._dict_value_tuple_tuple_elem_callable_abis_for_clean_signature(inner)
                )
                target.list_elem_dict_value_tuple_elem_dict_value_callable_abis = (
                    elem_dict_value_tuple_elem_dict_value_callable_abis
                    or self._dict_value_tuple_dict_value_callable_abis_for_clean_signature(inner)
                )
            target.list_elem_tuple_elem_callable_abis = elem_tuple_elem_callable_abis
            target.list_elem_tuple_elem_list_elem_callable_abis = elem_tuple_elem_list_elem_callable_abis
            target.list_elem_tuple_elem_tuple_elem_callable_abis = elem_tuple_elem_tuple_elem_callable_abis
            target.list_elem_tuple_elem_dict_value_callable_abis = elem_tuple_elem_dict_value_callable_abis
        elif isinstance(elem_type, HirDictType):
            target.dict_value_callable_abi = (
                elem_dict_value_callable_abi
                or self._dict_value_callable_abi_for_clean_signature(elem_type)
            )
            target.dict_value_list_elem_callable_abi = (
                elem_dict_value_list_elem_callable_abi
                or self._dict_value_list_elem_callable_abi_for_clean_signature(elem_type)
            )
            target.dict_value_tuple_elem_callable_abis = (
                elem_dict_value_tuple_elem_callable_abis
                or self._dict_value_tuple_callable_abis_for_clean_signature(elem_type)
            )
            target.dict_value_tuple_elem_list_elem_callable_abis = (
                elem_dict_value_tuple_elem_list_elem_callable_abis
                or self._dict_value_tuple_list_elem_callable_abis_for_clean_signature(elem_type)
            )
            target.dict_value_tuple_elem_tuple_elem_callable_abis = (
                elem_dict_value_tuple_elem_tuple_elem_callable_abis
                or self._dict_value_tuple_tuple_elem_callable_abis_for_clean_signature(elem_type)
            )
            target.dict_value_tuple_elem_dict_value_callable_abis = (
                elem_dict_value_tuple_elem_dict_value_callable_abis
                or self._dict_value_tuple_dict_value_callable_abis_for_clean_signature(elem_type)
            )
        elif isinstance(elem_type, HirTupleType):
            target.tuple_elem_callable_abis = elem_tuple_elem_callable_abis
            target.tuple_elem_list_elem_callable_abis = elem_tuple_elem_list_elem_callable_abis
            target.tuple_elem_tuple_elem_callable_abis = elem_tuple_elem_tuple_elem_callable_abis
            target.tuple_elem_dict_value_callable_abis = elem_tuple_elem_dict_value_callable_abis

    def _apply_dict_value_callable_metadata(
        self,
        target: MirVar,
        value_type: HirType | None,
        *,
        value_callable_abi: str | None = None,
        value_list_elem_callable_abi: str | None = None,
        value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        value_tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        value_ref_inner_callable_abi: str | None = None,
        callable_storage_abi=None,
    ) -> None:
        value_type = self._canonical_type(value_type)
        if callable_storage_abi is not None:
            target.callable_storage_abi = callable_storage_abi
        target_storage_abi = getattr(target, "callable_storage_abi", None)
        if (
            isinstance(value_type, (HirRefType, HirCrefType))
            and target_storage_abi is not None
            and getattr(target_storage_abi, "kind", None) == "ref"
        ):
            inner_storage_abi = self._ref_inner_callable_storage_abi(None, target_storage_abi)
            if inner_storage_abi is not None:
                target.ref_inner_callable_storage_abi = inner_storage_abi
        if isinstance(value_type, HirFuncType) and value_callable_abi is not None:
            target.callable_abi = value_callable_abi
        if (
            isinstance(value_type, (HirRefType, HirCrefType))
            and isinstance(self._canonical_type(value_type.inner), HirFuncType)
            and value_ref_inner_callable_abi is not None
        ):
            target.ref_inner_callable_abi = value_ref_inner_callable_abi
        if isinstance(value_type, HirListType):
            self._apply_list_element_callable_metadata(
                target,
                value_type,
                elem_list_elem_callable_abi=(
                    value_list_elem_callable_abi
                    or self._list_elem_list_elem_callable_abi_for_clean_signature(value_type)
                ),
                elem_tuple_elem_callable_abis=value_tuple_elem_callable_abis,
                elem_tuple_elem_list_elem_callable_abis=value_tuple_elem_list_elem_callable_abis,
                elem_tuple_elem_tuple_elem_callable_abis=value_tuple_elem_tuple_elem_callable_abis,
                elem_tuple_elem_dict_value_callable_abis=value_tuple_elem_dict_value_callable_abis,
            )
        elif isinstance(value_type, HirDictType):
            target.dict_value_callable_abi = (
                value_callable_abi
                or self._dict_value_callable_abi_for_clean_signature(value_type)
            )
            target.dict_value_list_elem_callable_abi = (
                value_list_elem_callable_abi
                or self._dict_value_list_elem_callable_abi_for_clean_signature(value_type)
            )
            target.dict_value_tuple_elem_callable_abis = (
                value_tuple_elem_callable_abis
                or self._dict_value_tuple_callable_abis_for_clean_signature(value_type)
            )
            target.dict_value_tuple_elem_list_elem_callable_abis = (
                value_tuple_elem_list_elem_callable_abis
                or self._dict_value_tuple_list_elem_callable_abis_for_clean_signature(value_type)
            )
            target.dict_value_tuple_elem_tuple_elem_callable_abis = (
                value_tuple_elem_tuple_elem_callable_abis
                or self._dict_value_tuple_tuple_elem_callable_abis_for_clean_signature(value_type)
            )
            target.dict_value_tuple_elem_dict_value_callable_abis = (
                value_tuple_elem_dict_value_callable_abis
                or self._dict_value_tuple_dict_value_callable_abis_for_clean_signature(value_type)
            )
        elif isinstance(value_type, HirTupleType):
            target.tuple_elem_callable_abis = value_tuple_elem_callable_abis
            target.tuple_elem_list_elem_callable_abis = value_tuple_elem_list_elem_callable_abis
            target.tuple_elem_tuple_elem_callable_abis = value_tuple_elem_tuple_elem_callable_abis
            target.tuple_elem_dict_value_callable_abis = value_tuple_elem_dict_value_callable_abis

    def _apply_dict_container_callable_metadata(
        self,
        target: MirVar,
        dict_type: HirType | None,
    ) -> None:
        dict_type = self._canonical_type(dict_type)
        if not isinstance(dict_type, HirDictType):
            return
        value_type = self._canonical_type(dict_type.value)
        if isinstance(value_type, HirFuncType):
            target.dict_value_callable_abi = self._dict_value_callable_abi_for_clean_signature(dict_type)
        elif isinstance(value_type, (HirListType, HirDictType)):
            target.dict_value_list_elem_callable_abi = (
                self._dict_value_list_elem_callable_abi_for_clean_signature(dict_type)
            )
        elif isinstance(value_type, HirTupleType):
            target.dict_value_tuple_elem_callable_abis = (
                self._dict_value_tuple_callable_abis_for_clean_signature(dict_type)
            )
            target.dict_value_tuple_elem_list_elem_callable_abis = (
                self._dict_value_tuple_list_elem_callable_abis_for_clean_signature(dict_type)
            )
            target.dict_value_tuple_elem_tuple_elem_callable_abis = (
                self._dict_value_tuple_tuple_elem_callable_abis_for_clean_signature(dict_type)
            )
            target.dict_value_tuple_elem_dict_value_callable_abis = (
                self._dict_value_tuple_dict_value_callable_abis_for_clean_signature(dict_type)
            )

    def _list_value_matches_elem_list_callable_abi(
        self,
        value: MirVar,
        value_type: HirType | None,
    ) -> bool:
        value_type = self._canonical_type(value_type)
        if not isinstance(value_type, HirListType):
            return False
        inner = self._canonical_type(value_type.inner)
        if isinstance(inner, HirFuncType):
            return getattr(value, "list_elem_callable_abi", None) == "clean"
        if isinstance(inner, HirListType):
            return getattr(value, "list_elem_list_elem_callable_abi", None) == "clean"
        if isinstance(inner, HirDictType):
            return (
                getattr(value, "list_elem_dict_value_callable_abi", None) == "clean"
                or getattr(value, "list_elem_dict_value_list_elem_callable_abi", None) == "clean"
                or getattr(value, "list_elem_dict_value_tuple_elem_callable_abis", None) is not None
                or getattr(value, "list_elem_dict_value_tuple_elem_list_elem_callable_abis", None) is not None
                or getattr(value, "list_elem_dict_value_tuple_elem_tuple_elem_callable_abis", None) is not None
                or getattr(value, "list_elem_dict_value_tuple_elem_dict_value_callable_abis", None) is not None
            )
        return False

    def _value_matches_dict_value_list_callable_abi(
        self,
        value: MirVar,
        value_type: HirType | None,
    ) -> bool:
        value_type = self._canonical_type(value_type)
        if isinstance(value_type, HirListType):
            return self._list_value_matches_elem_list_callable_abi(value, value_type)
        if isinstance(value_type, HirDictType):
            return getattr(value, "dict_value_list_elem_callable_abi", None) == "clean"
        return False

    def _dict_value_tuple_callable_abis_for_clean_signature(
        self,
        dict_type: HirType | None,
    ) -> tuple[str | None, ...] | None:
        dict_type = self._canonical_type(dict_type)
        if not isinstance(dict_type, HirDictType):
            return None
        direct_tuple_abis = self._tuple_type_callable_abis_for_clean_signature(dict_type.value)
        if direct_tuple_abis is not None:
            return direct_tuple_abis
        value_list = self._canonical_type(dict_type.value)
        if isinstance(value_list, HirListType):
            return self._list_elem_tuple_callable_abis_for_clean_signature(value_list)
        return None

    def _dict_value_tuple_list_elem_callable_abis_for_clean_signature(
        self,
        dict_type: HirType | None,
    ) -> tuple[str | None, ...] | None:
        dict_type = self._canonical_type(dict_type)
        if not isinstance(dict_type, HirDictType):
            return None
        direct_tuple_abis = self._tuple_type_list_elem_callable_abis_for_clean_signature(dict_type.value)
        if direct_tuple_abis is not None:
            return direct_tuple_abis
        value_list = self._canonical_type(dict_type.value)
        if isinstance(value_list, HirListType):
            return self._list_elem_tuple_list_elem_callable_abis_for_clean_signature(value_list)
        return None

    def _dict_value_tuple_tuple_elem_callable_abis_for_clean_signature(
        self,
        dict_type: HirType | None,
    ) -> tuple[tuple[str | None, ...] | None, ...] | None:
        dict_type = self._canonical_type(dict_type)
        if not isinstance(dict_type, HirDictType):
            return None
        direct_tuple_abis = self._tuple_type_tuple_elem_callable_abis_for_clean_signature(dict_type.value)
        if direct_tuple_abis is not None:
            return direct_tuple_abis
        value_list = self._canonical_type(dict_type.value)
        if isinstance(value_list, HirListType):
            return self._list_elem_tuple_tuple_elem_callable_abis_for_clean_signature(value_list)
        return None

    def _dict_value_tuple_dict_value_callable_abis_for_clean_signature(
        self,
        dict_type: HirType | None,
    ) -> tuple[str | None, ...] | None:
        dict_type = self._canonical_type(dict_type)
        if not isinstance(dict_type, HirDictType):
            return None
        direct_tuple_abis = self._tuple_type_dict_value_callable_abis_for_clean_signature(dict_type.value)
        if direct_tuple_abis is not None:
            return direct_tuple_abis
        value_list = self._canonical_type(dict_type.value)
        if isinstance(value_list, HirListType):
            return self._list_elem_tuple_dict_value_callable_abis_for_clean_signature(value_list)
        return None

    def _expr_lowers_to_clean_callable(self, expr: HirExpression | None) -> bool:
        if expr is None:
            return False
        if isinstance(expr, HirNameRef):
            alloc = getattr(self, "_var_map", {}).get(expr.name)
            if getattr(alloc, "callable_abi", None) == "clean":
                return True
            target = expr.resolved_def if isinstance(expr.resolved_def, HirFunction) else getattr(expr, "_function_value_target", None)
            if self._callable_target_can_use_clean_abi(target):
                return True
        if hasattr(self, "_expr_is_clean_callable_value"):
            return bool(self._expr_is_clean_callable_value(expr))
        return False

    def _lower_expr_with_callable_abi_context(
        self,
        expr: HirExpression,
        *,
        expected_type: HirType | None = None,
        allow_clean_callable: bool = True,
    ):
        expected_type = self._canonical_type(expected_type)
        force_legacy = (
            not allow_clean_callable
            and self._type_contains_runtime_callable_storage(expected_type)
        )
        needs_clean_context = allow_clean_callable and self._type_can_use_clean_callable_storage_context(expected_type)
        if not force_legacy and not needs_clean_context:
            return self._lower_expr(expr)
        expected_stack = getattr(self, "_expected_clean_callable_type_stack", [])
        legacy_stack = getattr(self, "_force_legacy_callable_value_stack", [])
        if allow_clean_callable and isinstance(expected_type, HirFuncType):
            self._expected_clean_callable_type_stack = [*expected_stack, expected_type]
        container_stack = getattr(self, "_expected_clean_container_type_stack", [])
        if allow_clean_callable and isinstance(expected_type, (HirListType, HirDictType, HirTupleType, HirSetType)):
            self._expected_clean_container_type_stack = [*container_stack, expected_type]
        tuple_stack = getattr(self, "_expected_tuple_elem_callable_abis_stack", [])
        if allow_clean_callable and isinstance(expected_type, HirTupleType):
            expected_tuple_abis = self._tuple_type_callable_abis_for_clean_signature(expected_type)
            if expected_tuple_abis is not None:
                self._expected_tuple_elem_callable_abis_stack = [*tuple_stack, expected_tuple_abis]
        if force_legacy:
            self._force_legacy_callable_value_stack = [*legacy_stack, True]
        try:
            return self._lower_expr(expr)
        finally:
            self._expected_clean_callable_type_stack = expected_stack
            self._expected_clean_container_type_stack = container_stack
            self._force_legacy_callable_value_stack = legacy_stack
            self._expected_tuple_elem_callable_abis_stack = tuple_stack

    def _force_legacy_callable_value_active(self) -> bool:
        return bool(getattr(self, "_force_legacy_callable_value_stack", []))

    def _expected_clean_callable_value_type(self) -> HirFuncType | None:
        stack = getattr(self, "_expected_clean_callable_type_stack", [])
        if not stack:
            return None
        expected = self._canonical_type(stack[-1])
        return expected if isinstance(expected, HirFuncType) else None

    def _get_field_idx(self, attr: HirAttr) -> int:
        """Resolve field name to index from class definition."""
        field_name = attr.name
        slice_idx = self._slice_field_idx(attr.obj, field_name)
        if slice_idx is not None:
            return slice_idx
        exception_record_idx = self._exception_record_field_idx(attr.obj, field_name)
        if exception_record_idx is not None:
            return exception_record_idx
        cls_name = self._class_hint_for_expr(attr.obj)
        if cls_name:
            fields = self._class_fields.get(cls_name, {})
            if field_name in fields:
                return fields[field_name]
            raise AttributeError(f"Class {cls_name} has no field {field_name}")

        matches = [(name, fields[field_name]) for name, fields in self._class_fields.items() if field_name in fields]
        if len(matches) == 1:
            return matches[0][1]
        if len(matches) > 1:
            classes = ', '.join(name for name, _ in matches)
            raise AttributeError(f"Ambiguous field {field_name}; found in {classes}")
        raise AttributeError(f"Unknown field {field_name}")

    def _class_field_type_for_attr(self, attr: HirAttr):
        field_name = attr.name
        if self._slice_field_idx(attr.obj, field_name) is not None:
            return None
        if self._exception_record_field_idx(attr.obj, field_name) is not None:
            return None
        cls_name = self._class_hint_for_expr(attr.obj)
        if cls_name:
            cls = self._classes.get(cls_name)
            fields = getattr(cls, "_field_types", {}) if cls is not None else {}
            return fields.get(field_name)

        matches = []
        for name, cls in self._classes.items():
            fields = getattr(cls, "_field_types", {}) or {}
            if field_name in fields:
                matches.append((name, fields[field_name]))
        if len(matches) == 1:
            return matches[0][1]
        return None

    def _slice_field_idx(self, obj: HirExpression, field_name: str) -> int | None:
        obj_type = self._canonical_type(getattr(obj, "resolved_type", None))
        if not isinstance(obj_type, HirUnresolvedType) or obj_type.name != "slice":
            return None
        indexes = {
            "start": 0,
            "stop": 1,
            "step": 2,
            "has_start": 3,
            "has_stop": 4,
            "has_step": 5,
        }
        if field_name not in indexes:
            raise AttributeError(f"slice has no field {field_name}")
        return indexes[field_name]

    def _exception_record_field_idx(self, obj: HirExpression, field_name: str) -> int | None:
        obj_type = self._canonical_type(getattr(obj, "resolved_type", None))
        if not is_exception_record_type(obj_type):
            return None
        return exception_record_field_index(field_name)

    def _class_hint_for_expr(self, expr: HirExpression) -> str | None:
        """Best-effort class name for a HIR expression in the current lowering scope."""
        if isinstance(getattr(expr, "resolved_type", None), HirVrefType):
            inner = expr.resolved_type.inner
            if isinstance(inner, HirUnresolvedType):
                return inner.name
        if isinstance(getattr(expr, "resolved_type", None), (HirRefType, HirCrefType)):
            inner = expr.resolved_type.inner
            if isinstance(inner, HirUnresolvedType) and inner.name in self._class_fields:
                return inner.name
        expr_type = getattr(expr, "resolved_type", None)
        if isinstance(expr_type, HirUnresolvedType) and expr_type.name in self._class_fields:
            return expr_type.name
        if isinstance(expr, HirNameRef):
            var = self._var_map.get(expr.name)
            if var and getattr(var, 'type_hint', None):
                return var.type_hint
            for param in getattr(self._current_func, "params", []):
                if param.name == f"%{expr.name}" and getattr(param, "type_hint", None):
                    return param.type_hint
            if expr.resolved_type and isinstance(expr.resolved_type, HirUnresolvedType):
                return expr.resolved_type.name if expr.resolved_type.name in self._class_fields else None
        if isinstance(expr, HirAttr):
            expr_type = getattr(expr, "resolved_type", None)
            if isinstance(expr_type, HirUnresolvedType) and expr_type.name in self._class_fields:
                return expr_type.name
        if isinstance(expr, HirCall) and isinstance(expr.callee, HirNameRef):
            target = expr.callee.resolved_def
            if isinstance(target, HirClass):
                return target.name
        return None

    def _complete_call_args(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
    ) -> list[HirExpression]:
        """Fill keyword/default arguments for a statically resolved call."""
        kwargs = kwargs or {}
        completed = list(args)
        param_offset = 1 if skip_self and func.params and func.params[0].name == 'self' else 0
        params = func.params[param_offset:]
        captured_count = len(func.captured_vars if hasattr(func, 'captured_vars') else [])
        callable_param_count = len(params) - captured_count

        for param in params[len(completed):callable_param_count]:
            if param.name in kwargs:
                completed.append(kwargs[param.name])
            elif param.default is not None:
                completed.append(param.default)
            elif kwargs:
                # Let the existing verifier/type inference own the diagnostic for
                # missing required arguments. Lowering keeps the original arity.
                break

        return completed

    def _make_const_0(self, mf):
        v = mf.new_var("zero")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ADD, dest=v,
            lhs=MirOperand(kind='const', value=0), rhs=MirOperand(kind='const', value=0)))
        return v

    def _make_const_1(self, mf):
        v = mf.new_var("one")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ADD, dest=v,
            lhs=MirOperand(kind='const', value=1), rhs=MirOperand(kind='const', value=0)))
        return v

    def _zero_value(self, mf, typ):
        v = mf.new_var("zero")
        v.type = typ
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ZERO, dest=v,
            lhs=MirOperand(kind='const', value=0, type=typ),
        ))
        return v

    def _array_size(self, typ) -> int:
        typ = self._canonical_type(typ)
        if not isinstance(typ, HirArrayType):
            raise TypeError(f"Expected array type, got {typ}")
        size = typ.size
        if hasattr(size, "value"):
            size = size.value
        return int(size)

    def _emit_range_condition(self, cur_val: MirVar, end_val: MirVar, step_val: MirVar, step_expr: HirExpression | None) -> MirVar:
        mf = self._current_func
        if step_expr is None or self._is_positive_constant(step_expr):
            cmp_v = mf.new_var("cmp")
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CMP_LT, dest=cmp_v,
                lhs=MirOperand(kind='var', value=cur_val),
                rhs=MirOperand(kind='var', value=end_val)))
            return cmp_v
        if self._is_negative_constant(step_expr):
            cmp_v = mf.new_var("cmp")
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CMP_GT, dest=cmp_v,
                lhs=MirOperand(kind='var', value=cur_val),
                rhs=MirOperand(kind='var', value=end_val)))
            return cmp_v

        zero_v = self._make_const_0(mf)
        step_pos = mf.new_var("step_pos")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CMP_GT, dest=step_pos,
            lhs=MirOperand(kind='var', value=step_val),
            rhs=MirOperand(kind='var', value=zero_v)))
        step_neg = mf.new_var("step_neg")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CMP_LT, dest=step_neg,
            lhs=MirOperand(kind='var', value=step_val),
            rhs=MirOperand(kind='var', value=zero_v)))
        cur_lt_end = mf.new_var("cur_lt_end")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CMP_LT, dest=cur_lt_end,
            lhs=MirOperand(kind='var', value=cur_val),
            rhs=MirOperand(kind='var', value=end_val)))
        cur_gt_end = mf.new_var("cur_gt_end")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CMP_GT, dest=cur_gt_end,
            lhs=MirOperand(kind='var', value=cur_val),
            rhs=MirOperand(kind='var', value=end_val)))
        pos_ok = mf.new_var("range_pos_ok")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.AND, dest=pos_ok,
            lhs=MirOperand(kind='var', value=step_pos),
            rhs=MirOperand(kind='var', value=cur_lt_end)))
        neg_ok = mf.new_var("range_neg_ok")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.AND, dest=neg_ok,
            lhs=MirOperand(kind='var', value=step_neg),
            rhs=MirOperand(kind='var', value=cur_gt_end)))
        cond_v = mf.new_var("range_cond")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.OR, dest=cond_v,
            lhs=MirOperand(kind='var', value=pos_ok),
            rhs=MirOperand(kind='var', value=neg_ok)))
        return cond_v

    def _is_struct_type(self, type_ann) -> bool:
        """Check if a type annotation is a class (struct) type."""
        if type_ann is None:
            return False
        if isinstance(type_ann, HirUnresolvedType):
            # Check if the name is a known class
            return type_ann.name in self._class_fields
        return False

    def _class_name_from_type(self, typ) -> str | None:
        typ = self._canonical_type(typ)
        if isinstance(typ, HirUnresolvedType) and typ.name in self._class_fields:
            return typ.name
        return None

    def _map_binop(self, op: str) -> Opcode:
        mapping = {
            '+': Opcode.ADD, '-': Opcode.SUB,
            '*': Opcode.MUL, '/': Opcode.DIV,
            '//': Opcode.IDIV, '%': Opcode.MOD,
            '==': Opcode.CMP_EQ, '!=': Opcode.CMP_NE,
            '<': Opcode.CMP_LT, '<=': Opcode.CMP_LE,
            '>': Opcode.CMP_GT, '>=': Opcode.CMP_GE,
            'and': Opcode.AND, 'or': Opcode.OR,
            '&': Opcode.AND, '|': Opcode.OR, '^': Opcode.XOR,
            '<<': Opcode.SHL, '>>': Opcode.SHR,
        }
        try:
            return mapping[op]
        except KeyError as exc:
            raise ValueError(f"Unsupported direct numeric opcode fallback for operator {op!r}") from exc

    def _get_operator_method(self, op: str) -> str | None:
        """Map an operator to the primitive method name used by grounding."""
        op_methods = {
            '+': '__add__', '-': '__sub__', '*': '__mul__', '/': '__div__',
            '//': '__truncdiv__', '%': '__mod__',
            '&': '__and__', '|': '__or__', '^': '__xor__',
            '<<': '__lshift__', '>>': '__rshift__',
            '==': '__eq__', '!=': '__ne__', '<': '__lt__', '<=': '__le__',
            '>': '__gt__', '>=': '__ge__',
            '[': '__getitem__',
        }
        return op_methods.get(op)

    def _emit_grounded_call(self, name: str, args: list[HirExpression]) -> MirVar:
        """Emit a MIR CALL to a grounded extern function."""
        lowered_args = [self._lower_expr(a)[0] for a in args]
        v = self._current_func.new_var("gcall")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CALL, dest=v,
            lhs=MirOperand(kind='const', value=name),
            rhs=MirOperand(kind='const', value=lowered_args),
        ))
        return v
