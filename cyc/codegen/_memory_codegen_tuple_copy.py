"""Memory codegen 的 tuple_copy 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.codegen.memory import (
    CallableStorageAbi,
    HirArrayType,
    HirDictType,
    HirFuncType,
    HirListType,
    HirSetType,
    HirTupleType,
    dict_value_callable_storage_abi,
    is_variant_family_type,
    list_element_callable_storage_abi,
    set_element_callable_storage_abi,
    tuple_child_callable_storage_metadata,
)


class _MemoryCodegenTupleCopy:
    """封装 memory codegen 的 tuple_copy 阶段。"""

    def _emit_tuple_copy_value(
        self,
        tuple_value,
        tuple_type: HirTupleType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ):
        copied = tuple_value
        for index, element_type in enumerate(tuple_type.elements):
            elem_meta = tuple_child_callable_storage_metadata(
                index,
                callable_storage_abi=callable_storage_abi,
                elem_callable_abis=tuple_elem_callable_abis,
                elem_list_elem_callable_abis=tuple_elem_list_elem_callable_abis,
                elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
                elem_dict_value_callable_abis=tuple_elem_dict_value_callable_abis,
            )
            if elem_meta.get("callable_storage_abi") is not None:
                copied = self._emit_tuple_element_copy(
                    copied,
                    index,
                    element_type,
                    callable_storage_abi=elem_meta.get("callable_storage_abi"),
                )
                continue
            copied = self._emit_tuple_element_copy(
                copied,
                index,
                element_type,
                callable_storage_abi=elem_meta.get("callable_storage_abi"),
                callable_abi=elem_meta.get("callable_abi"),
                list_elem_callable_abi=elem_meta.get("list_elem_callable_abi"),
                tuple_elem_callable_abis=elem_meta.get("tuple_elem_callable_abis"),
                dict_value_callable_abi=elem_meta.get("dict_value_callable_abi"),
            )
        return copied

    def _emit_tuple_element_copy(
        self,
        tuple_value,
        index: int,
        element_type,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        callable_abi: str | None = None,
        list_elem_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_callable_abi: str | None = None,
    ):
        if isinstance(element_type, HirFuncType):
            clean = self._callable_metadata_uses_clean_abi(
                callable_abi=callable_abi,
                callable_storage_abi=callable_storage_abi,
            )
            if not clean:
                self._reject_legacy_callable_value_generation("tuple callable element copy")
            element = self._extract_value(tuple_value, index, name="tuple_copy_callable")
            copied = self._emit_callable_copy_value(
                element,
                element_type,
                clean=True,
            )
            return self._insert_value(tuple_value, copied, index, name="tuple_copy_value")
        if isinstance(element_type, HirListType):
            element = self._extract_value(tuple_value, index, name="tuple_copy_list")
            copied = self._emit_list_copy_value(
                element,
                element_type,
                "tuple_copy_list",
                callable_storage_abi=list_element_callable_storage_abi(callable_storage_abi),
                elem_callable_abi=list_elem_callable_abi,
            )
            return self._insert_value(tuple_value, copied, index, name="tuple_copy_value")
        if isinstance(element_type, HirDictType):
            element = self._extract_value(tuple_value, index, name="tuple_copy_dict")
            dict_value_type = element_type.value
            copied = self._emit_dict_copy_value(
                element,
                element_type,
                "tuple_copy_dict",
                callable_storage_abi=dict_value_callable_storage_abi(callable_storage_abi),
                value_callable_abi=(
                    dict_value_callable_abi if isinstance(dict_value_type, HirFuncType) else None
                ),
                value_list_elem_callable_abi=(
                    dict_value_callable_abi if isinstance(dict_value_type, (HirListType, HirDictType)) else None
                ),
                value_tuple_elem_callable_abis=(
                    self._dict_value_tuple_callable_abis_for_clean_signature(element_type)
                    if dict_value_callable_abi == "clean" and isinstance(dict_value_type, HirTupleType)
                    else None
                ),
                value_tuple_elem_list_elem_callable_abis=(
                    self._dict_value_tuple_list_elem_callable_abis_for_clean_signature(element_type)
                    if dict_value_callable_abi == "clean" and isinstance(dict_value_type, HirTupleType)
                    else None
                ),
                value_tuple_elem_tuple_elem_callable_abis=(
                    self._dict_value_tuple_tuple_elem_callable_abis_for_clean_signature(element_type)
                    if dict_value_callable_abi == "clean" and isinstance(dict_value_type, HirTupleType)
                    else None
                ),
                value_tuple_elem_dict_value_callable_abis=(
                    self._dict_value_tuple_dict_value_callable_abis_for_clean_signature(element_type)
                    if dict_value_callable_abi == "clean" and isinstance(dict_value_type, HirTupleType)
                    else None
                ),
            )
            return self._insert_value(tuple_value, copied, index, name="tuple_copy_value")
        if isinstance(element_type, HirSetType):
            element = self._extract_value(tuple_value, index, name="tuple_copy_set")
            copied = self._emit_set_copy_value(
                element,
                element_type,
                "tuple_copy_set",
                callable_storage_abi=set_element_callable_storage_abi(callable_storage_abi),
            )
            return self._insert_value(tuple_value, copied, index, name="tuple_copy_value")
        if isinstance(element_type, HirArrayType):
            element = self._extract_value(tuple_value, index, name="tuple_copy_array")
            copied = self._retain_array_for_value_boundary(
                element,
                element_type,
                callable_storage_abi=(
                    callable_storage_abi
                    if callable_storage_abi is not None and callable_storage_abi.kind == "array"
                    else None
                ),
            )
            return self._insert_value(tuple_value, copied, index, name="tuple_copy_value")
        if is_variant_family_type(element_type):
            element = self._extract_value(tuple_value, index, name="tuple_copy_variant")
            copied = self._retain_variant_for_value_boundary(
                element,
                element_type,
                callable_storage_abi=(
                    callable_storage_abi
                    if callable_storage_abi is not None and callable_storage_abi.kind == "variant"
                    else None
                ),
            )
            return self._insert_value(tuple_value, copied, index, name="tuple_copy_value")
        if isinstance(element_type, HirTupleType):
            element = self._extract_value(tuple_value, index, name="tuple_copy_nested")
            copied = self._emit_tuple_copy_value(
                element,
                element_type,
                callable_storage_abi=callable_storage_abi if callable_storage_abi is not None and callable_storage_abi.kind == "tuple" else None,
                tuple_elem_callable_abis=tuple_elem_callable_abis,
            )
            return self._insert_value(tuple_value, copied, index, name="tuple_copy_value")
        return tuple_value
